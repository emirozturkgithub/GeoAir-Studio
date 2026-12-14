from importlib.util import find_spec
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@unittest.skipUnless(find_spec("PySide6"), "PySide6-Essentials kurulu değil.")
class DirectBgImageInteractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    @staticmethod
    def _board_to_widget(board, bx: float, by: float):
        from PySide6.QtCore import QPointF
        from geoair.config import BOARD_SIZE
        from geoair.geometry import Fit

        win = Fit.inside(BOARD_SIZE, (max(1, board.width()), max(1, board.height())))
        wx = win.x + (bx / BOARD_SIZE[0]) * win.width
        wy = win.y + (by / BOARD_SIZE[1]) * win.height
        return QPointF(wx, wy)

    def _send_mouse(self, widget, etype, pos, buttons=None):
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication

        if buttons is None:
            buttons = Qt.MouseButton.NoButton if etype == QEvent.Type.MouseButtonRelease else Qt.MouseButton.LeftButton
        gpos = QPointF(widget.mapToGlobal(pos.toPoint()))
        ev = QMouseEvent(
            etype,
            pos,
            gpos,
            Qt.MouseButton.LeftButton,
            buttons,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(widget, ev)

    def test_select_tool_click_selects_drags_resizes_deselects_and_deletes_bg_image(self):
        from PySide6.QtCore import QEvent, QRectF, Qt
        from PySide6.QtGui import QColor, QImage, QKeyEvent
        from PySide6.QtWidgets import QApplication
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            window._dismiss_onboarding_card()
            self.app.processEvents()

            # Load an image (400x200 -> 2:1 aspect) onto the board
            img = QImage(400, 200, QImage.Format.Format_ARGB32)
            img.fill(QColor("#38bdf8"))
            self.assertTrue(window.board.set_background_qimage(img, label="test_img"))
            # Shrink initial rect into interior so corners & empty margin are easy to click
            window.board.bg_image_rect = QRectF(300.0, 200.0, 400.0, 200.0)
            window.board._bg_base_size = (400.0, 200.0)
            window.board.bg_image_scale = 1.0
            window._sync_bg_image_controls()
            self.app.processEvents()

            # Switching to Pen tool deselects image so user can draw over it cleanly
            window._select_tool("pen")
            self.app.processEvents()
            self.assertFalse(window.board.bg_image_selected)

            # Switch to Select tool and click directly inside the image -> selects image
            window._select_tool("select")
            self.app.processEvents()
            self.assertEqual(set(window.board._bg_handle_points().keys()), {"tl", "tr", "bl", "br"})

            start_pt = self._board_to_widget(window.board, 450.0, 300.0)
            drag_pt = self._board_to_widget(window.board, 530.0, 340.0)
            self._send_mouse(window.board, QEvent.Type.MouseButtonPress, start_pt)
            self.assertTrue(window.board.bg_image_selected)
            self._send_mouse(window.board, QEvent.Type.MouseMove, drag_pt)
            self._send_mouse(window.board, QEvent.Type.MouseButtonRelease, drag_pt)
            self.app.processEvents()

            # Image moved right (+80) and down (+40), preserving size, synced to BoardPage
            moved_rect = window.board.bg_image_rect
            self.assertAlmostEqual(moved_rect.left(), 380.0, delta=3.0)
            self.assertAlmostEqual(moved_rect.top(), 240.0, delta=3.0)
            self.assertAlmostEqual(moved_rect.width(), 400.0, delta=2.0)
            self.assertAlmostEqual(moved_rect.height(), 200.0, delta=2.0)
            self.assertEqual(window.page_manager.current.bg_image_rect, moved_rect)

            # Resize from bottom-right corner handle ("br") -> preserves 2:1 aspect & updates slider/label/page
            br_x, br_y = window.board._bg_handle_points()["br"]
            br_start = self._board_to_widget(window.board, br_x, br_y)
            br_end = self._board_to_widget(window.board, br_x + 120.0, br_y + 60.0)
            self._send_mouse(window.board, QEvent.Type.MouseButtonPress, br_start)
            self._send_mouse(window.board, QEvent.Type.MouseMove, br_end)
            self._send_mouse(window.board, QEvent.Type.MouseButtonRelease, br_end)
            self.app.processEvents()

            resized_rect = window.board.bg_image_rect
            self.assertGreater(resized_rect.width(), 490.0)
            self.assertAlmostEqual(resized_rect.width() / resized_rect.height(), 2.0, delta=0.05)
            expected_pct = int(round(window.board.bg_image_scale * 100))
            self.assertEqual(window.bg_scale_slider.value(), expected_pct)
            self.assertEqual(window.bg_scale_label.text(), f"%{expected_pct}")
            self.assertAlmostEqual(window.page_manager.current.bg_image_scale, window.board.bg_image_scale, places=3)

            # Clicking empty area outside image deselects it
            empty_pt = self._board_to_widget(window.board, 60.0, 60.0)
            self._send_mouse(window.board, QEvent.Type.MouseButtonPress, empty_pt)
            self._send_mouse(window.board, QEvent.Type.MouseButtonRelease, empty_pt)
            self.app.processEvents()
            self.assertFalse(window.board.bg_image_selected)

            # Re-select image and delete it via Delete key handler
            inside_pt = self._board_to_widget(window.board, resized_rect.center().x(), resized_rect.center().y())
            self._send_mouse(window.board, QEvent.Type.MouseButtonPress, inside_pt)
            self._send_mouse(window.board, QEvent.Type.MouseButtonRelease, inside_pt)
            self.assertTrue(window.board.bg_image_selected)

            window._delete_selected_strokes()
            self.app.processEvents()
            self.assertIsNone(window.board.bg_image)
            self.assertFalse(window.board.bg_image_selected)
            self.assertFalse(window.bg_scale_slider.isEnabled())

            # Also verify Board.keyPressEvent directly removes a selected image on Key_Delete
            self.assertTrue(window.board.set_background_qimage(img, label="test_img_2"))
            self.assertTrue(window.board.bg_image_selected)
            del_ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Delete, Qt.KeyboardModifier.NoModifier)
            QApplication.sendEvent(window.board, del_ev)
            self.app.processEvents()
            self.assertIsNone(window.board.bg_image)
            self.assertFalse(window.board.bg_image_selected)
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
