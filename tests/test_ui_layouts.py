from importlib.util import find_spec
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from geoair.config import BOARD_SIZE
from geoair.drawing import StrokeEngine
from geoair.geometry import Fit
from geoair.toolbar import AirToolbar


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

            swatches = [button for button in toolbar.dock_buttons if button.kind == "color"]
            self.assertEqual([swatch.value for swatch in swatches],
                             ["#000000", "#ffffff", "#ff0000", "#00ff00"])
            for swatch in swatches:
                self.assertEqual(toolbar.hit_test(swatch.rect.center), swatch)
                toolbar.apply(swatch.id, drawing)
                self.assertEqual(drawing.color, swatch.value)


@unittest.skipUnless(find_spec("PySide6"), "PySide6-Essentials kurulu değil.")
class ModernLayoutQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_flat_board_tools_menu_dispatches_actions_in_focus_layout(self):
        from PySide6.QtWidgets import QPushButton, QWidgetAction
        from geoair.board import BOARD_MODES, BOARD_MODE_LABELS
        from geoair.gestures import PenEvent
        from geoair.raster import GUIDE_ORDER, GUIDE_LABELS
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        self.addCleanup(window.close)
        window.resize(1366, 768)
        window.show()
        window.set_layout_mode("odak")
        self.app.processEvents()

        button = window.findChild(QPushButton, "BoardToolsButton")
        self.assertTrue(button.isVisible())
        menu = button.menu()
        self.assertFalse(any(action.menu() for action in menu.actions()))
        self.assertEqual(
            [section.defaultWidget().text() for section in menu.actions() if isinstance(section, QWidgetAction)],
            ["Şekiller", "Tahta"],
        )
        smart, convert, guide, environment = [
            action for action in menu.actions() if action.isEnabled() and not action.isSeparator()
        ]
        self.assertEqual([action.shortcut().toString() for action in (smart, convert, guide, environment)],
                         ["S", "G", "K", "B"])

        was_enabled = window.drawing.smart_shapes
        smart.trigger()
        self.assertEqual(window.drawing.smart_shapes, not was_enabled)
        self.assertEqual(smart.isChecked(), not was_enabled)
        if window.drawing.smart_shapes:
            smart.trigger()

        drawing = window.drawing
        for i in range(12):
            drawing.handle(PenEvent("begin" if i == 0 else "point", i * 20_000_000,
                                    (350 + 16 * i, 200), None), 0.30)
        drawing.finish()
        self.assertIsNone(drawing.strokes[-1].shape)
        convert.trigger()
        self.assertEqual(drawing.strokes[-1].shape, "line")

        guide.trigger()
        environment.trigger()
        self.assertEqual((window.board.guide, window.board.board_mode), (GUIDE_ORDER[1], BOARD_MODES[1]))
        menu.aboutToShow.emit()
        self.assertIn(GUIDE_LABELS[window.board.guide], guide.text())
        self.assertIn(BOARD_MODE_LABELS[window.board.board_mode], environment.text())

    def test_image_picker_keeps_ink_above_image_and_preserves_history(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtGui import QColor, QImage
        from PySide6.QtTest import QTest
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        self.addCleanup(window.close)
        window.show()
        self.app.processEvents()
        board = window.board
        center = board.rect().center()
        self.assertFalse(window.remove_image_action.isEnabled())
        with TemporaryDirectory() as folder:
            png = Path(folder) / "üçgen.png"
            jpg = png.with_suffix(".JPG")
            image = QImage(100, 100, QImage.Format.Format_RGB32)
            image.fill(QColor("red"))
            self.assertTrue(image.save(str(png)))
            image.fill(QColor("blue"))
            self.assertTrue(image.save(str(jpg)))
            with patch("geoair.ui.QFileDialog.getOpenFileName", side_effect=[
                (str(png), ""), (str(jpg), ""), ("", "")
            ]):
                window.open_image_action.trigger()
                self.assertTrue(window.remove_image_action.isEnabled())
                shot = board.grab().toImage()
                self.assertEqual(shot.pixelColor(shot.rect().center()), QColor("red"))
                self.assertNotEqual(shot.pixelColor(shot.width() // 8, shot.height() // 2), QColor("red"))

                QTest.mousePress(board, Qt.MouseButton.LeftButton, pos=center - QPoint(60, 0))
                QTest.mouseMove(board, center + QPoint(60, 0))
                QTest.mouseRelease(board, Qt.MouseButton.LeftButton, pos=center + QPoint(60, 0))
                self.assertEqual(len(window.drawing.strokes), 1)
                shot = board.grab().toImage()
                self.assertGreater(shot.pixelColor(shot.rect().center()).green(), 180)
                window.open_image_action.trigger()
                self.assertEqual(len(window.drawing.strokes), 1)
                window._undo()
                window.open_image_action.trigger()  # Cancel leaves the replacement intact.
                shot = board.grab().toImage()
                self.assertGreater(shot.pixelColor(shot.rect().center()).blue(), 230)
                window.remove_image_action.trigger()
                self.assertFalse(window.remove_image_action.isEnabled())
                window._redo()
                self.assertEqual(len(window.drawing.strokes), 1)
                window._undo()
                shot = board.grab().toImage()
                self.assertLess(shot.pixelColor(shot.rect().center()).blue(), 100)

    def test_drop_single_local_image_and_reject_invalid_replacements(self):
        from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
        from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent, QImage
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        self.addCleanup(window.close)
        window.show()
        self.app.processEvents()

        def drop(*urls):
            mime = QMimeData()
            mime.setUrls(list(urls))
            args = (QPoint(200, 200), Qt.DropAction.CopyAction, mime,
                    Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            enter = QDragEnterEvent(*args)
            self.app.sendEvent(window.board, enter)
            if not enter.isAccepted():
                return False
            event = QDropEvent(*args)
            self.app.sendEvent(window.board, event)
            return event.isAccepted()

        with TemporaryDirectory() as folder:
            path = Path(folder) / "soru.jpeg"
            url = QUrl.fromLocalFile(str(path))
            image = QImage(80, 60, QImage.Format.Format_RGB32)
            image.fill(QColor("green"))
            self.assertTrue(image.save(str(path)))
            self.assertTrue(drop(url))
            self.assertTrue(window.remove_image_action.isEnabled())
            window._handle_pointer_event("begin", (460, 240), False, 0)
            window._handle_pointer_event("end", (460, 240), False, 1)
            before = window.board.grab().toImage()
            jpeg = path.read_bytes()
            for invalid in (b"bad jpeg", jpeg[:-2]):
                path.write_bytes(invalid)
                self.assertFalse(drop(url))
                self.assertIn("açılamadı", window.statusBar().currentMessage())
            self.assertFalse(drop(QUrl.fromLocalFile(str(path.with_suffix(".txt")))))
            self.assertIn("PNG", window.statusBar().currentMessage())
            self.assertFalse(drop(url, url))
            self.assertFalse(drop(QUrl("https://example.org/soru.png")))
            self.assertEqual(window.board.grab().toImage(), before)
            self.assertTrue(window.drawing.undo())

    def test_studio_ders_odak_layouts_render_and_sync_controls(self):
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        window.show()
        self.app.processEvents()
        try:
            self.assertEqual(window.layout_mode, "studio")
            self.assertTrue(window.layout_buttons["studio"].isChecked())
            self.assertFalse(window.studio_rail.isHidden())
            self.assertFalse(window.studio_inspector.isHidden())
            self.assertTrue(window.ders_bar.isHidden())
            self.assertEqual(window.toolbar.dock_position, "left")
            window.grab()

            # Slider <-> spinbox sync & Studio swatch color selection
            window.width_slider.setValue(14)
            self.assertEqual((window.drawing.width, window.width_spin.value()), (14, 14))
            colors = ["#000000", "#ffffff", "#ff0000", "#00ff00"]
            self.assertEqual(list(window.studio_color_buttons), colors)
            self.assertTrue(window.studio_color_buttons["#ffffff"].isChecked())
            for color in colors:
                window.studio_color_buttons[color].click()
                self.assertEqual(window.drawing.color, color)
                self.assertTrue(window.studio_color_buttons[color].isChecked())

            # Ders layout
            window.set_layout_mode("ders")
            self.app.processEvents()
            self.assertTrue(window.studio_rail.isHidden())
            self.assertTrue(window.studio_inspector.isHidden())
            self.assertFalse(window.ders_bar.isHidden())
            self.assertEqual(window.toolbar.theme, "nordic")
            self.assertEqual(list(window.ders_color_buttons), colors)
            self.assertTrue(window.ders_color_buttons["#00ff00"].isChecked())
            for color in reversed(colors):
                window.ders_color_buttons[color].click()
                self.assertEqual(window.drawing.color, color)
                self.assertTrue(window.ders_color_buttons[color].isChecked())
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
            self.assertEqual(window.drawing.color, "#000000")
            for color in colors:
                window._activate_toolbar_button(f"color:{color}")
                self.assertEqual(window.drawing.color, color)
            window.grab()

            # Settings drawer toggle works across layouts
            window.settings_toggle.setChecked(True)
            self.assertFalse(window.settings_drawer.isHidden())
            window.settings_toggle.setChecked(False)
            self.assertTrue(window.settings_drawer.isHidden())
            window.layout_buttons["studio"].click()
            self.assertTrue(window.studio_color_buttons["#00ff00"].isChecked())
        finally:
            window.close()
