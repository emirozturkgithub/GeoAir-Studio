from importlib.util import find_spec
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from geoair.config import BOARD_SIZE
from geoair.drawing import StrokeEngine
from geoair.geometry import Fit
from geoair.toolbar import AirToolbar, ODAK_COLORS


class BottomCapsuleTests(unittest.TestCase):
    def test_bottom_capsule_fits_16_9_and_4_3_and_popovers_open_above(self):
        drawing = StrokeEngine()
        for size in ((1280, 720), (640, 480)):
            area = Fit.inside(size, BOARD_SIZE)
            toolbar = AirToolbar(area=area, dock_position="bottom")
            self.assertGreaterEqual(toolbar.dock_rect.x, area.x)
            self.assertLessEqual(toolbar.dock_rect.right, area.x + area.width)
            self.assertGreater(toolbar.dock_rect.y, area.y + area.height * 0.6)

            pen_btn = next(b for b in toolbar.dock_buttons if b.id == "dock:pen")
            self.assertIsNotNone(toolbar.hit_test(pen_btn.rect.center))
            toolbar.apply("dock:pen", drawing)
            self.assertIsNotNone(toolbar.popover_rect)
            self.assertLess(toolbar.popover_rect.bottom, toolbar.dock_rect.y)

            swatch = next(b for b in toolbar.dock_buttons if b.id == f"color:{ODAK_COLORS[0]}")
            toolbar.apply(swatch.id, drawing)
            self.assertEqual(drawing.color, ODAK_COLORS[0])


@unittest.skipUnless(find_spec("PySide6"), "PySide6-Essentials kurulu değil.")
class ModernLayoutQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_studio_ders_odak_layouts_render_and_sync_controls(self):
        from geoair.ui import MainWindow, STUDIO_COLORS

        window = MainWindow(auto_scan=False)
        window.show()
        self.app.processEvents()
        try:
            # Default Studio layout
            self.assertEqual(window.layout_mode, "studio")
            self.assertFalse(window.studio_rail.isHidden())
            self.assertFalse(window.studio_inspector.isHidden())
            self.assertTrue(window.ders_bar.isHidden())
            self.assertEqual(window.toolbar.dock_position, "left")
            window.grab()

            # Slider <-> spinbox sync & Studio swatch color selection
            window.width_slider.setValue(14)
            self.assertEqual((window.drawing.width, window.width_spin.value()), (14, 14))
            window.studio_color_buttons[STUDIO_COLORS[2]].click()
            self.assertEqual(window.drawing.color, STUDIO_COLORS[2])

            # Ders layout
            window.set_layout_mode("ders")
            self.app.processEvents()
            self.assertTrue(window.studio_rail.isHidden())
            self.assertTrue(window.studio_inspector.isHidden())
            self.assertFalse(window.ders_bar.isHidden())
            self.assertEqual(window.toolbar.theme, "nordic")
            window.grab()

            # Odak layout
            window.set_layout_mode("odak")
            self.app.processEvents()
            self.assertTrue(window.studio_rail.isHidden())
            self.assertTrue(window.studio_inspector.isHidden())
            self.assertTrue(window.ders_bar.isHidden())
            self.assertEqual(window.toolbar.dock_position, "bottom")
            self.assertFalse(window.toolbar.collapsed)
            self.assertEqual(window.board.camera_status_pill, "Kamera kapalı")
            window.grab()

            # Settings drawer toggle works across layouts
            window.settings_toggle.setChecked(True)
            self.assertFalse(window.settings_drawer.isHidden())
            window.settings_toggle.setChecked(False)
            self.assertTrue(window.settings_drawer.isHidden())
        finally:
            window.close()
