from importlib.util import find_spec
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

THEMES = ("goodnotes_light", "apple_dark", "notion_dark")


@unittest.skipUnless(find_spec("PySide6"), "PySide6-Essentials kurulu değil.")
class HudThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def _board(self, theme):
        from geoair.board import Board
        from geoair.drawing import StrokeEngine
        from geoair.telemetry import Telemetry

        board = Board(StrokeEngine(), Telemetry())
        board.ui_theme = theme
        return board

    def _render(self, board):
        from PySide6.QtGui import QColor, QImage, QPainter
        from geoair.config import BOARD_SIZE

        img = QImage(*BOARD_SIZE, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor("#808080"))
        painter = QPainter(img)
        try:
            board._paint_indicators(painter)
        finally:
            painter.end()
        return img

    def test_hud_palette_matches_spec_for_all_three_themes(self):
        from PySide6.QtGui import QColor

        expected = {
            "goodnotes_light": {
                "bg": QColor(255, 255, 255, 238),
                "border": QColor(15, 23, 42, 26),
                "shadow": QColor(15, 23, 42, 22),
                "text": QColor("#18181b"),
                "muted": QColor("#64748b"),
                "accent": QColor("#2563eb"),
                "accent_bg": QColor(37, 99, 235, 26),
                "warn_dot": QColor("#d97706"),
            },
            "apple_dark": {
                "bg": QColor(30, 30, 35, 228),
                "border": QColor(255, 255, 255, 28),
                "shadow": QColor(0, 0, 0, 95),
                "text": QColor("#f4f4f5"),
                "muted": QColor("#a1a1aa"),
                "accent": QColor("#38bdf8"),
                "accent_bg": QColor(56, 189, 248, 36),
                "warn_dot": QColor("#fbbf24"),
            },
            "notion_dark": {
                "bg": QColor(37, 37, 37, 240),
                "border": QColor(255, 255, 255, 24),
                "shadow": QColor(0, 0, 0, 80),
                "text": QColor("#ebebea"),
                "muted": QColor("#9b9a97"),
                "accent": QColor("#529cca"),
                "accent_bg": QColor(82, 156, 202, 36),
                "warn_dot": QColor("#dfab01"),
            },
        }
        for theme in THEMES:
            with self.subTest(theme=theme):
                pal = self._board(theme)._hud_palette()
                self.assertEqual(set(pal), set(expected[theme]))
                for key, col in expected[theme].items():
                    self.assertEqual(pal[key].getRgb(), col.getRgb(), f"{theme}.{key}")

    def test_hud_pill_uses_theme_background_and_no_legacy_navy(self):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QImage, QPainter

        for theme in THEMES:
            with self.subTest(theme=theme):
                board = self._board(theme)
                img = QImage(120, 60, QImage.Format.Format_ARGB32_Premultiplied)
                img.fill(QColor("#808080"))
                painter = QPainter(img)
                try:
                    board._draw_hud_pill(painter, QRectF(20, 10, 80, 30), 12.0)
                finally:
                    painter.end()
                pal = board._hud_palette()
                centre = img.pixelColor(60, 25)
                # Pixel must be the palette bg composited over grey, never legacy navy (15,23,42)
                bg = pal["bg"]
                a = bg.alphaF()
                for got, src in ((centre.red(), bg.red()), (centre.green(), bg.green()), (centre.blue(), bg.blue())):
                    self.assertAlmostEqual(got, round(src * a + 128 * (1 - a)), delta=12)  # soft shadow shows through bg alpha
                self.assertNotEqual((centre.red(), centre.green(), centre.blue()), (15, 23, 42))

    def test_status_pill_renders_per_theme_and_close_hit_still_dismisses(self):
        from geoair.config import BOARD_SIZE

        for theme in THEMES:
            with self.subTest(theme=theme):
                board = self._board(theme)
                dismissed = []
                board.on_status_dismissed = lambda: dismissed.append(True)
                board.live_status_text = "Elini kameraya göster"
                board.live_status_color = "#94a3b8"
                img = self._render(board)
                self.assertIsNotNone(board._status_close_rect)
                # Pill body takes the theme background colour
                rect = board._status_close_rect
                probe = img.pixelColor(int(rect.left() - 6), int(rect.top() - 1))
                pal = board._hud_palette()
                self.assertNotEqual(probe.getRgb()[:3], (128, 128, 128))
                if theme == "goodnotes_light":
                    self.assertGreater(probe.red(), 200)
                else:
                    self.assertLess(probe.red(), 80)
                self.assertEqual(pal["bg"].getRgb()[:3] != (15, 23, 42), True)

                # Click on the × area dismisses; outside does not
                self.assertFalse(board.hit_status_close((BOARD_SIZE[0] * 0.25, BOARD_SIZE[1] * 0.5)))
                self.assertFalse(board.live_status_dismissed)
                c = rect.center()
                self.assertTrue(board.hit_status_close((c.x(), c.y())))
                self.assertTrue(board.live_status_dismissed)
                self.assertEqual(dismissed, [True])
                self.assertIsNone(board._status_close_rect)
                self._render(board)
                self.assertIsNone(board._status_close_rect)

    def test_camera_zoom_and_env_badges_render_without_error_in_all_themes(self):
        for theme in THEMES:
            for level in ("warn", "alert"):
                with self.subTest(theme=theme, level=level):
                    board = self._board(theme)
                    board.camera_status_pill = "Kamera açık"
                    board.camera_pill_active = True
                    board.two_hand_zoom_text = "İki El Yakınlaştırma (Tahta) • %120"
                    board.env_warning_text = "Ortam çok karanlık"
                    board.env_warning_level = level
                    before = self._render(self._board(theme))
                    after = self._render(board)
                    self.assertNotEqual(before, after)
                    # Zoom badge region (top centre) must no longer be plain background
                    from geoair.config import BOARD_SIZE

                    self.assertNotEqual(
                        after.pixelColor(BOARD_SIZE[0] // 2 - 70, 31).getRgb(),
                        before.pixelColor(BOARD_SIZE[0] // 2 - 70, 31).getRgb(),
                    )

    def test_selection_badge_uses_hud_pill_not_legacy_navy(self):
        from PySide6.QtGui import QColor, QImage, QPainter
        from geoair.config import BOARD_SIZE

        for theme in THEMES:
            with self.subTest(theme=theme):
                board = self._board(theme)
                board.drawing.selected_uids = {1}
                board.drawing.selection_bounds = lambda: (400.0, 300.0, 600.0, 420.0)
                img = QImage(*BOARD_SIZE, QImage.Format.Format_ARGB32_Premultiplied)
                img.fill(QColor("#808080"))
                painter = QPainter(img)
                try:
                    board._paint_selection_overlay(painter)
                finally:
                    painter.end()
                # Badge sits above the box: search the strip for legacy navy fill
                navy = QColor(15, 23, 42)
                found_navy = any(
                    abs(img.pixelColor(x, y).red() - navy.red()) < 4
                    and abs(img.pixelColor(x, y).green() - navy.green()) < 4
                    and abs(img.pixelColor(x, y).blue() - navy.blue()) < 4
                    for x in range(400, 600, 5)
                    for y in range(250, 296, 3)
                )
                self.assertFalse(found_navy)

    def test_mic_toast_removed_and_record_popover_matches_hud_accent(self):
        import geoair.ui as ui_mod

        # The floating "Mikrofon açık/kapalı" toast no longer exists (it overlapped the status pill)
        self.assertFalse(hasattr(ui_mod, "_MicToastWidget"))
        for theme in THEMES:
            with self.subTest(theme=theme):
                pal = self._board(theme)._hud_palette()
                tp = ui_mod._RecordPopover._PALETTES[theme]
                self.assertEqual(tp["accent"].getRgb(), pal["accent"].getRgb())
                self.assertEqual(tp["border"].getRgb(), pal["border"].getRgb())
                self.assertEqual(tp["text"].name().lower(), pal["text"].name().lower())


if __name__ == "__main__":
    unittest.main()
