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

    def test_air_select_tool_selects_drags_resizes_and_keeps_bg_image_selected(self):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QImage
        from geoair.gestures import PenEvent
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            window._dismiss_onboarding_card()
            self.app.processEvents()

            img = QImage(400, 200, QImage.Format.Format_ARGB32)
            img.fill(QColor("#38bdf8"))
            self.assertTrue(window.board.set_background_qimage(img, label="air_img"))
            window.board.bg_image_rect = QRectF(300.0, 200.0, 400.0, 200.0)
            window.board._bg_base_size = (400.0, 200.0)
            window.board.bg_image_scale = 1.0
            window.board.set_background_image_selected(False)
            window._select_tool("select")
            self.app.processEvents()
            self.assertFalse(window.board.bg_image_selected)

            # Air pinch begin inside image selects & starts drag without marquee
            self.assertTrue(window._handle_air_bg_image_event(PenEvent("begin", 1_000_000, (450.0, 300.0), 0.2)))
            self.assertTrue(window.board.bg_image_selected)
            self.assertTrue(window._air_bg_dragging)
            self.assertIsNone(window.drawing.select_box)

            # Air point drags image smoothly (+80, +40)
            self.assertTrue(window._handle_air_bg_image_event(PenEvent("point", 2_000_000, (530.0, 340.0), 0.2)))
            self.assertAlmostEqual(window.board.bg_image_rect.left(), 380.0, delta=2.0)
            self.assertAlmostEqual(window.board.bg_image_rect.top(), 240.0, delta=2.0)

            # Air end finishes drag but keeps image selected for two-hand zoom or "Tamam, Üzerine Yaz"
            self.assertTrue(window._handle_air_bg_image_event(PenEvent("end", 3_000_000)))
            self.assertFalse(window._air_bg_dragging)
            self.assertTrue(window.board.bg_image_selected)

            # While selected, pinching a corner handle resizes proportionally and keeps selection
            br_x, br_y = window.board._bg_handle_points()["br"]
            self.assertTrue(window._handle_air_bg_image_event(PenEvent("begin", 4_000_000, (br_x, br_y), 0.2)))
            self.assertTrue(window._handle_air_bg_image_event(PenEvent("point", 5_000_000, (br_x + 100.0, br_y + 50.0), 0.2)))
            self.assertTrue(window._handle_air_bg_image_event(PenEvent("end", 6_000_000)))
            self.assertGreater(window.board.bg_image_rect.width(), 480.0)
            self.assertAlmostEqual(
                window.board.bg_image_rect.width() / window.board.bg_image_rect.height(),
                2.0,
                delta=0.05,
            )
            self.assertTrue(window.board.bg_image_selected)

            # Verify themed glass capsule paints cleanly in all 3 themes
            for theme in ("goodnotes_light", "apple_dark", "notion_dark"):
                window._set_ui_theme(theme)
                self.app.processEvents()
                window.board.grab()

            # Pinching "✓ Tamam, Üzerine Yaz" closes selection
            done_center = window.board._bg_action_rects()["done"].center()
            self.assertTrue(
                window._handle_air_bg_image_event(
                    PenEvent("begin", 7_000_000, (done_center.x(), done_center.y()), 0.2)
                )
            )
            self.assertFalse(window.board.bg_image_selected)
        finally:
            window.close()

    def test_bg_action_capsule_air_dwell_hitbox_and_two_hand_rotation_deadzone(self):
        from math import cos, radians, sin
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QImage
        from geoair.config import BOARD_SIZE
        from geoair.environment import TwoHandZoomController
        from geoair.observations import HandObservation
        from geoair.ui import MainWindow

        def _pinch_hand(cx: float, cy: float):
            pts = [(cx, cy)] * 21
            pts[0] = (cx, cy + 0.14)
            pts[9] = (cx, cy + 0.02)
            pts[4] = (cx - 0.005, cy)
            pts[8] = (cx + 0.005, cy)
            return tuple(pts)

        def _two_hand_obs(t_ms: int, angle_deg: float, half_dist: float = 0.20):
            rad = radians(angle_deg)
            dx = half_dist * cos(rad)
            dy = half_dist * sin(rad)
            h1 = _pinch_hand(0.5 - dx, 0.5 - dy)
            h2 = _pinch_hand(0.5 + dx, 0.5 + dy)
            return HandObservation(t_ms * 1_000_000, BOARD_SIZE, h1, (), h2)

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            window._dismiss_onboarding_card()
            self.app.processEvents()

            img = QImage(400, 200, QImage.Format.Format_ARGB32)
            img.fill(QColor("#38bdf8"))
            self.assertTrue(window.board.set_background_qimage(img, label="rot_img"))
            window.board.bg_image_rect = QRectF(400.0, 240.0, 400.0, 200.0)
            window.board._bg_base_size = (400.0, 200.0)
            window.board.bg_image_scale = 1.0
            window.board.set_background_image_selected(True)
            self.app.processEvents()

            # 1) +8 px expanded air-dwell hit-test on "✓ Tamam, Üzerine Yaz" and "✕ Resmi Kaldır"
            done_rect = window.board._bg_action_rects()["done"]
            expanded_pt = (done_rect.left() - 6.0, done_rect.center().y())
            air_btn, in_ui, _root_pt = window._air_button_at_board_point(expanded_pt)
            self.assertIs(air_btn, window._air_bg_done_btn)
            self.assertTrue(in_ui)
            air_btn.click()
            self.assertFalse(window.board.bg_image_selected)

            # Re-select and test "✕ Resmi Kaldır" air-dwell proxy
            window.board.set_background_image_selected(True)
            clear_rect = window.board._bg_action_rects()["clear"]
            air_btn2, in_ui2, _ = window._air_button_at_board_point(
                (clear_rect.right() + 6.0, clear_rect.center().y())
            )
            self.assertIs(air_btn2, window._air_bg_clear_btn)
            self.assertTrue(in_ui2)

            # 2) Two-hand rotation with ±8° deadzone
            ctrl = TwoHandZoomController(confirm_frames=2, rotation_deadzone_deg=8.0)
            ctrl.update(_two_hand_obs(10, 0.0), 1.0, current_angle=0.0, mirror=False)
            active, _ = ctrl.update(_two_hand_obs(40, 0.0), 1.0, current_angle=0.0, mirror=False)
            self.assertTrue(active)
            self.assertIsNone(ctrl.target_angle)

            # Small jitter (+5° within ±8° deadzone) must NOT rotate the image
            ctrl.update(_two_hand_obs(70, 5.0), 1.0, current_angle=0.0, mirror=False)
            self.assertIsNone(ctrl.target_angle)
            self.assertAlmostEqual(window.board.bg_image_angle, 0.0, places=3)

            # Crossing ±8° deadzone (+22°) smoothly rotates the image
            for step_idx, deg in enumerate((14.0, 22.0, 26.0), start=1):
                ctrl.update(
                    _two_hand_obs(100 + step_idx * 30, deg),
                    1.0,
                    current_angle=window.board.bg_image_angle,
                    mirror=False,
                )
                if ctrl.target_angle is not None:
                    window.board.set_background_image_angle(ctrl.target_angle)
            self.assertGreater(window.board.bg_image_angle, 5.0)
            # Action capsule remains upright & within board bounds while rotated
            rot_actions = window.board._bg_action_rects()
            self.assertIn("done", rot_actions)
            self.assertIn("clear", rot_actions)
            self.assertEqual(rot_actions["done"].top(), rot_actions["clear"].top())
            window.board.grab()
        finally:
            window.close()

    def test_selected_shapes_and_freehand_transform_and_single_step_undo(self):
        from geoair.drawing import StrokeEngine
        from geoair.gestures import PenEvent

        engine = StrokeEngine()

        # 1) Rectangle (2-point shape -> 4 rotated corners)
        engine.tool = "shape"
        engine.shape = "rect"
        engine.handle(PenEvent("begin", 1_000_000, (200.0, 200.0), 0.2), 0.25)
        engine.handle(PenEvent("point", 2_000_000, (400.0, 300.0), 0.2), 0.25)
        engine.handle(PenEvent("end", 3_000_000), 0.25)

        # 2) Triangle (2-point shape -> 3 rotated corners)
        engine.shape = "triangle"
        engine.handle(PenEvent("begin", 4_000_000, (500.0, 200.0), 0.2), 0.25)
        engine.handle(PenEvent("point", 5_000_000, (660.0, 340.0), 0.2), 0.25)
        engine.handle(PenEvent("end", 6_000_000), 0.25)

        # 3) Freehand stroke
        engine.tool = "pen"
        engine.handle(PenEvent("begin", 7_000_000, (300.0, 420.0), 0.2), 0.25)
        engine.handle(PenEvent("point", 8_000_000, (360.0, 450.0), 0.2), 0.25)
        engine.handle(PenEvent("point", 9_000_000, (420.0, 430.0), 0.2), 0.25)
        engine.handle(PenEvent("end", 10_000_000), 0.25)

        self.assertEqual(len(engine.strokes), 3)
        orig_snapshot = [(s.shape, tuple(pt.point for pt in s.samples)) for s in engine.strokes]
        engine.selected_uids = {s.uid for s in engine.strokes}

        center = engine.begin_selection_transform()
        self.assertIsNotNone(center)
        self.assertTrue(engine.transform_selection(scale=1.25, angle_deg=35.0))
        self.assertTrue(engine.commit_selection_transform())

        rect_s = next(s for s in engine.strokes if s.shape == "rect")
        tri_s = next(s for s in engine.strokes if s.shape == "triangle")
        free_s = next(s for s in engine.strokes if s.shape is None)
        self.assertEqual(len(rect_s.samples), 4)
        self.assertEqual(len(tri_s.samples), 3)
        self.assertNotEqual(tuple(pt.point for pt in free_s.samples), orig_snapshot[2][1])

        # Single-step Ctrl+Z undo restores all 3 strokes to exact pre-transform geometry
        self.assertTrue(engine.undo())
        restored = [(s.shape, tuple(pt.point for pt in s.samples)) for s in engine.strokes]
        self.assertEqual(restored, orig_snapshot)

    def test_delete_key_deletes_selected_strokes_with_hidden_equation_panel_and_focus_click(self):
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtWidgets import QApplication
        from geoair.gestures import PenEvent
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            window._dismiss_onboarding_card()
            self.app.processEvents()
            self.assertEqual(window.board.focusPolicy(), Qt.FocusPolicy.ClickFocus)

            # Draw two rectangles
            window.drawing.tool = "shape"
            window.drawing.shape = "rect"
            for i, ox in enumerate((200.0, 520.0)):
                t0 = (i + 1) * 10_000_000
                window.drawing.handle(PenEvent("begin", t0, (ox, 200.0), 0.2), 0.25)
                window.drawing.handle(PenEvent("point", t0 + 1000, (ox + 140.0, 320.0), 0.2), 0.25)
                window.drawing.handle(PenEvent("end", t0 + 2000), 0.25)
            self.assertEqual(len(window.drawing.strokes), 2)

            # Focus visible equation_panel input_edit: Delete MUST NOT delete selected stroke
            window._toggle_equation_panel()
            self.app.processEvents()
            window.equation_panel.input_edit.setFocus()
            self.app.processEvents()
            window.drawing.selected_uids = {window.drawing.strokes[0].uid}
            del_ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Delete, Qt.KeyboardModifier.NoModifier)
            QApplication.sendEvent(window, del_ev)
            self.app.processEvents()
            self.assertEqual(len(window.drawing.strokes), 2)

            # Hide equation_panel (hidden input_edit should no longer block Delete!)
            window.equation_panel.hide()
            self.app.processEvents()
            QApplication.sendEvent(window, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Delete, Qt.KeyboardModifier.NoModifier))
            self.app.processEvents()
            self.assertEqual(len(window.drawing.strokes), 1)
            self.assertEqual(len(window.page_manager.current.strokes), 1)

            # Clicking board moves focus to board and Backspace deletes remaining selected stroke
            empty_pt = self._board_to_widget(window.board, 80.0, 80.0)
            self._send_mouse(window.board, QEvent.Type.MouseButtonPress, empty_pt)
            self._send_mouse(window.board, QEvent.Type.MouseButtonRelease, empty_pt)
            self.app.processEvents()
            window.drawing.selected_uids = {window.drawing.strokes[0].uid}
            QApplication.sendEvent(window.board, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Backspace, Qt.KeyboardModifier.NoModifier))
            self.app.processEvents()
            self.assertEqual(len(window.drawing.strokes), 0)
            self.assertEqual(len(window.page_manager.current.strokes), 0)
        finally:
            window.close()

    def test_right_click_drag_and_shift_wheel_rotate_bg_image_and_selected_strokes(self):
        from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt
        from PySide6.QtGui import QColor, QImage, QMouseEvent, QWheelEvent
        from PySide6.QtWidgets import QApplication
        from geoair.gestures import PenEvent
        from geoair.ui import MainWindow

        def send_right_mouse(widget, etype, pos, buttons):
            gpos = QPointF(widget.mapToGlobal(pos.toPoint()))
            ev = QMouseEvent(
                etype,
                pos,
                gpos,
                Qt.MouseButton.RightButton,
                buttons,
                Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(widget, ev)

        def send_shift_wheel(widget, pos, delta_y: int = 120):
            ev = QWheelEvent(
                pos,
                QPointF(widget.mapToGlobal(pos.toPoint())),
                QPoint(0, 0),
                QPoint(0, delta_y),
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.ShiftModifier,
                Qt.ScrollPhase.NoScrollPhase,
                False,
            )
            QApplication.sendEvent(widget, ev)

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            window._dismiss_onboarding_card()
            self.app.processEvents()

            # Snappier two-hand confirm_frames == 3
            self.assertEqual(window._two_hand_zoom.confirm_frames, 3)

            # 1) Selected bg_image: Right-click + drag from anywhere rotates around center
            img = QImage(400, 200, QImage.Format.Format_ARGB32)
            img.fill(QColor("#38bdf8"))
            self.assertTrue(window.board.set_background_qimage(img, label="rclick_img"))
            window.board.bg_image_rect = QRectF(400.0, 260.0, 400.0, 200.0)  # center = (600, 360)
            window.board._bg_base_size = (400.0, 200.0)
            window.board.bg_image_scale = 1.0
            window.board.set_background_image_selected(True)
            self.app.processEvents()

            p_start = self._board_to_widget(window.board, 800.0, 360.0)  # 0 deg from (600, 360)
            p_drag = self._board_to_widget(window.board, 600.0, 560.0)   # +90 deg from (600, 360)
            send_right_mouse(window.board, QEvent.Type.MouseButtonPress, p_start, Qt.MouseButton.RightButton)
            send_right_mouse(window.board, QEvent.Type.MouseMove, p_drag, Qt.MouseButton.RightButton)
            send_right_mouse(window.board, QEvent.Type.MouseButtonRelease, p_drag, Qt.MouseButton.NoButton)
            self.app.processEvents()
            self.assertAlmostEqual(window.board.bg_image_angle, 90.0, delta=3.0)
            self.assertAlmostEqual(window.page_manager.current.bg_image_angle, window.board.bg_image_angle, delta=0.5)

            # Shift + Wheel rotates selected bg_image in 10° steps
            send_shift_wheel(window.board, p_drag, 120)
            self.app.processEvents()
            self.assertAlmostEqual(window.board.bg_image_angle, 100.0, delta=3.0)

            # 2) Selected shape: Right-click + drag rotates & commits single Ctrl+Z undo step
            window.board.set_background_image_selected(False)
            window.drawing.tool = "shape"
            window.drawing.shape = "rect"
            window.drawing.handle(PenEvent("begin", 1_000_000, (500.0, 260.0), 0.2), 0.25)
            window.drawing.handle(PenEvent("point", 2_000_000, (700.0, 460.0), 0.2), 0.25)
            window.drawing.handle(PenEvent("end", 3_000_000), 0.25)
            rect_orig = tuple(s.point for s in window.drawing.strokes[-1].samples)
            window.drawing.selected_uids = {window.drawing.strokes[-1].uid}

            s_start = self._board_to_widget(window.board, 850.0, 360.0)
            s_drag = self._board_to_widget(window.board, 777.0, 537.0)  # +45 deg around (600, 360)
            send_right_mouse(window.board, QEvent.Type.MouseButtonPress, s_start, Qt.MouseButton.RightButton)
            send_right_mouse(window.board, QEvent.Type.MouseMove, s_drag, Qt.MouseButton.RightButton)
            send_right_mouse(window.board, QEvent.Type.MouseButtonRelease, s_drag, Qt.MouseButton.NoButton)
            self.app.processEvents()
            rect_rotated = tuple(s.point for s in window.drawing.strokes[-1].samples)
            self.assertNotEqual(rect_rotated, rect_orig)

            # Shift + Wheel on selected shape rotates an extra +10°
            send_shift_wheel(window.board, s_drag, 120)
            self.app.processEvents()
            rect_wheeled = tuple(s.point for s in window.drawing.strokes[-1].samples)
            self.assertNotEqual(rect_wheeled, rect_rotated)

            # Undo steps cleanly back through wheel step then right-click drag step
            self.assertTrue(window.drawing.undo())
            self.assertEqual(tuple(s.point for s in window.drawing.strokes[-1].samples), rect_rotated)
            self.assertTrue(window.drawing.undo())
            self.assertEqual(tuple(s.point for s in window.drawing.strokes[-1].samples), rect_orig)
        finally:
            window.close()

    def test_two_hand_override_takes_over_single_hand_drag_and_commits_single_undo(self):
        from geoair.drawing import PenEvent
        from geoair.tracking import HandObservation
        from geoair.ui import MainWindow

        def make_pinch_lm(cx: float, cy: float) -> tuple[tuple[float, float], ...]:
            pts = [(cx, cy + 0.16)] * 21
            pts[0] = (cx, cy + 0.16)
            pts[2] = (cx - 0.03, cy + 0.08)
            pts[3] = (cx - 0.01, cy + 0.04)
            pts[4] = (cx - 0.004, cy)
            pts[5] = (cx - 0.03, cy + 0.06)
            pts[6] = (cx - 0.01, cy + 0.03)
            pts[7] = (cx, cy + 0.015)
            pts[8] = (cx + 0.004, cy)
            pts[9] = (cx, cy + 0.06)
            pts[13] = (cx + 0.03, cy + 0.06)
            pts[17] = (cx + 0.06, cy + 0.07)
            return tuple(pts)

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            window._dismiss_onboarding_card()
            self.app.processEvents()

            # Create and select a rectangle
            window.drawing.tool = "shape"
            window.drawing.shape = "rect"
            window.drawing.handle(PenEvent("begin", 1_000_000, (500.0, 260.0), 0.2), 0.25)
            window.drawing.handle(PenEvent("point", 2_000_000, (700.0, 460.0), 0.2), 0.25)
            window.drawing.handle(PenEvent("end", 3_000_000), 0.25)
            orig_pts = tuple(s.point for s in window.drawing.strokes[-1].samples)
            window._select_tool("select")
            window.drawing.selected_uids = {window.drawing.strokes[-1].uid}

            # Simulate an active single-hand drag in select mode (single_hand_drawing == True)
            window.drawing.handle(PenEvent("begin", 10_000_000, (600.0, 360.0), 0.2), 0.25)
            window.gesture.active = True
            self.assertTrue(window.drawing.has_active)
            self.assertFalse(window.gesture.palm_eraser)

            # Now a 2nd hand enters while single-hand drag is still active!
            class _StubQueue:
                def __init__(self):
                    self.items = []

                def drain(self):
                    out = list(self.items)
                    self.items.clear()
                    return out, 0

            class _StubFrames:
                def peek(self):
                    return None

            class _StubSession:
                alive = True

                def __init__(self):
                    self.output = _StubQueue()
                    self.frames = _StubFrames()

                def status(self):
                    return None, None

            stub_session = _StubSession()
            window.session = stub_session
            window.accept_from = 0

            frames = [
                ((0.35, 0.50), (0.65, 0.50)),
                ((0.35, 0.50), (0.65, 0.50)),
                ((0.35, 0.50), (0.65, 0.50)),
                ((0.30, 0.42), (0.70, 0.58)),  # spread wider + rotated
                ((0.28, 0.38), (0.72, 0.62)),
            ]
            t_ns = 20_000_000
            for p1, p2 in frames:
                obs = HandObservation(
                    time_ns=t_ns,
                    frame_size=(1280, 720),
                    landmarks=make_pinch_lm(*p1),
                    depths=(0.0,) * 21,
                    secondary_landmarks=make_pinch_lm(*p2),
                )
                stub_session.output.items.append(obs)
                window._tick()
                t_ns += 33_000_000

            self.assertTrue(window._two_hand_zoom.active)
            self.assertTrue(window._shape_zoom_active)
            self.assertFalse(window.gesture.palm_eraser)

            # Release 2nd hand -> commits transform cleanly in a single undo step
            obs_release = HandObservation(
                time_ns=t_ns,
                frame_size=(1280, 720),
                landmarks=make_pinch_lm(0.5, 0.5),
                depths=(0.0,) * 21,
            )
            stub_session.output.items.append(obs_release)
            window._tick()
            self.assertFalse(window._shape_zoom_active)
            transformed_pts = tuple(s.point for s in window.drawing.strokes[-1].samples)
            self.assertNotEqual(transformed_pts, orig_pts)

            # Single Ctrl+Z undo restores original pre-transform points
            self.assertTrue(window.drawing.undo())
            post_first_undo = tuple(s.point for s in window.drawing.strokes[-1].samples)
            if post_first_undo != orig_pts:
                window.drawing.undo()
            self.assertEqual(tuple(s.point for s in window.drawing.strokes[-1].samples), orig_pts)
        finally:
            window.session = None
            window.close()

    def test_selected_shape_aero_action_capsule_themes_and_air_dwell_delete_or_done(self):
        from geoair.drawing import PenEvent
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            window._dismiss_onboarding_card()
            self.app.processEvents()

            # Create and select a rectangle
            window.drawing.tool = "shape"
            window.drawing.shape = "rect"
            window.drawing.handle(PenEvent("begin", 1_000_000, (480.0, 260.0), 0.2), 0.25)
            window.drawing.handle(PenEvent("point", 2_000_000, (760.0, 460.0), 0.2), 0.25)
            window.drawing.handle(PenEvent("end", 3_000_000), 0.25)
            uid = window.drawing.strokes[-1].uid
            window._select_tool("select")
            window.drawing.selected_uids = {uid}

            # Render across all 3 themes + Aero glass without error
            for theme_name in ("goodnotes_light", "apple_dark", "notion_dark"):
                window._set_ui_theme(theme_name)
                window.board.aero_glass = True
                window.board.update()
                self.app.processEvents()
                rects = window.board._selection_action_rects()
                self.assertIn("done", rects)
                self.assertIn("delete", rects)
                self.assertLessEqual(rects["done"].height(), 26.0)
                self.assertLessEqual(rects["delete"].height(), 26.0)

            rects = window.board._selection_action_rects()
            done_pt = (rects["done"].center().x(), rects["done"].center().y())
            del_pt = (rects["delete"].center().x(), rects["delete"].center().y())
            self.assertEqual(window.board._hit_selection_action(done_pt, pad=8.0), "done")
            self.assertEqual(window.board._hit_selection_action(del_pt, pad=8.0), "delete")

            # Air hit-test resolves to the proxy buttons and clicking "✓ Tamam" clears selection
            btn_done, inside_done, _ = window._air_button_at_board_point(done_pt)
            self.assertIs(btn_done, window._air_sel_done_btn)
            self.assertTrue(inside_done)
            btn_done.click()
            self.assertEqual(window.drawing.selected_uids, set())
            self.assertEqual(len(window.drawing.strokes), 1)

            # Re-select and air-click "✕ Sil" -> deletes shape, undoable with Ctrl+Z
            window.drawing.selected_uids = {uid}
            btn_del, inside_del, _ = window._air_button_at_board_point(del_pt)
            self.assertIs(btn_del, window._air_sel_delete_btn)
            self.assertTrue(inside_del)
            btn_del.click()
            self.assertEqual(len(window.drawing.strokes), 0)
            self.assertEqual(window.drawing.selected_uids, set())

            self.assertTrue(window.drawing.undo())
            self.assertEqual(len(window.drawing.strokes), 1)
        finally:
            window.close()

    def test_stroke_lock_disabled_for_selected_shape_or_bg_image_and_enabled_in_pen_mode(self):
        from PySide6.QtGui import QColor, QImage
        from geoair.drawing import PenEvent
        from geoair.observations import HandObservation
        from geoair.ui import MainWindow

        def make_pinch_lm(cx: float, cy: float) -> tuple[tuple[float, float], ...]:
            pts = [(cx, cy + 0.16)] * 21
            pts[0] = (cx, cy + 0.16)
            pts[2] = (cx - 0.03, cy + 0.08)
            pts[3] = (cx - 0.01, cy + 0.04)
            pts[4] = (cx - 0.004, cy)
            pts[5] = (cx - 0.03, cy + 0.06)
            pts[6] = (cx - 0.01, cy + 0.03)
            pts[7] = (cx, cy + 0.015)
            pts[8] = (cx + 0.004, cy)
            pts[9] = (cx, cy + 0.06)
            pts[13] = (cx + 0.03, cy + 0.06)
            pts[17] = (cx + 0.06, cy + 0.07)
            return tuple(pts)

        class _StubQueue:
            def __init__(self):
                self.items = []

            def drain(self):
                out = list(self.items)
                self.items.clear()
                return out, 0

        class _StubFrames:
            def peek(self):
                return None

        class _StubSession:
            alive = True

            def __init__(self):
                self.output = _StubQueue()
                self.frames = _StubFrames()
                self.stroke_lock_calls: list[bool] = []

            def status(self):
                return None, None

            def set_stroke_lock(self, locked: bool):
                self.stroke_lock_calls.append(bool(locked))

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            window._dismiss_onboarding_card()
            self.app.processEvents()

            stub = _StubSession()
            window.session = stub
            window.accept_from = 0

            # Create and select a rectangle
            window.drawing.tool = "shape"
            window.drawing.shape = "rect"
            window.drawing.handle(PenEvent("begin", 1_000_000, (500.0, 260.0), 0.2), 0.25)
            window.drawing.handle(PenEvent("point", 2_000_000, (700.0, 460.0), 0.2), 0.25)
            window.drawing.handle(PenEvent("end", 3_000_000), 0.25)
            uid = window.drawing.strokes[-1].uid

            # 1) Selected shape in select mode with gesture.active=True -> set_stroke_lock(False)
            window._select_tool("select")
            window.accept_from = 0
            window.drawing.selected_uids = {uid}
            window.gesture.active = True
            stub.stroke_lock_calls.clear()
            stub.output.items.append(
                HandObservation(20_000_000, (1280, 720), make_pinch_lm(0.5, 0.5), (0.0,) * 21)
            )
            window._tick()
            self.assertTrue(stub.stroke_lock_calls)
            self.assertFalse(stub.stroke_lock_calls[-1])

            # 2) Selected background image with gesture.active=True -> set_stroke_lock(False)
            window._select_tool("pen")
            window.accept_from = 0
            window.drawing.selected_uids = set()
            img = QImage(200, 120, QImage.Format.Format_ARGB32)
            img.fill(QColor("#38bdf8"))
            self.assertTrue(window.board.set_background_qimage(img, label="lock_img"))
            window.board.set_background_image_selected(True)
            window.gesture.active = True
            stub.stroke_lock_calls.clear()
            stub.output.items.append(
                HandObservation(53_000_000, (1280, 720), make_pinch_lm(0.5, 0.5), (0.0,) * 21)
            )
            window._tick()
            self.assertTrue(stub.stroke_lock_calls)
            self.assertFalse(stub.stroke_lock_calls[-1])

            # 3) Normal pen mode (no bg_image_selected) with gesture.active=True -> set_stroke_lock(True)
            window._select_tool("pen")
            window.accept_from = 0
            window.board.set_background_image_selected(False)
            window.gesture.active = True
            stub.stroke_lock_calls.clear()
            stub.output.items.append(
                HandObservation(86_000_000, (1280, 720), make_pinch_lm(0.5, 0.5), (0.0,) * 21)
            )
            window._tick()
            self.assertTrue(stub.stroke_lock_calls)
            self.assertTrue(stub.stroke_lock_calls[-1])
        finally:
            window.session = None
            window.close()

    def test_restyle_selected_color_and_width_with_undo_and_style_capsule_hits(self):
        from geoair.drawing import PenEvent
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            window._dismiss_onboarding_card()
            self.app.processEvents()

            # Create and select a rectangle
            window.drawing.tool = "shape"
            window.drawing.shape = "rect"
            window.drawing.color = "#1d4ed8"
            window.drawing.width = 4
            window.drawing.handle(PenEvent("begin", 1_000_000, (460.0, 240.0), 0.2), 0.25)
            window.drawing.handle(PenEvent("point", 2_000_000, (740.0, 420.0), 0.2), 0.25)
            window.drawing.handle(PenEvent("end", 3_000_000), 0.25)
            orig_color = window.drawing.strokes[-1].color
            orig_width = window.drawing.strokes[-1].width
            window._select_tool("select")
            window.drawing.selected_uids = {window.drawing.strokes[-1].uid}

            # 1) restyle_selected updates color & width, keeps selection, and undoes in 1 Ctrl+Z step
            changed = window.drawing.restyle_selected(color="#EF4444", width=10)
            self.assertEqual(changed, 1)
            self.assertEqual(len(window.drawing.selected_uids), 1)
            self.assertEqual(window.drawing.strokes[-1].color, "#EF4444")
            self.assertEqual(window.drawing.strokes[-1].width, 10)
            self.assertTrue(window.drawing.undo())
            self.assertEqual(window.drawing.strokes[-1].color, orig_color)
            self.assertEqual(window.drawing.strokes[-1].width, orig_width)

            # Re-select after undo and verify dock color + thickness slider restyle without leaving select mode
            window.drawing.selected_uids = {window.drawing.strokes[-1].uid}
            window._select_preset_color("#22C55E")
            self.assertEqual(window.drawing.tool, "select")
            self.assertEqual(window.drawing.strokes[-1].color, "#22C55E")
            window.dock_thickness_slider.setValue(12)
            self.app.processEvents()
            self.assertEqual(window.drawing.tool, "select")
            self.assertEqual(window.drawing.strokes[-1].width, 12)

            # 2) Capsule "style" button opens mini style strip with color dots + width_down/width_up
            rects = window.board._selection_action_rects()
            self.assertIn("style", rects)
            style_pt = (rects["style"].center().x(), rects["style"].center().y())
            self.assertEqual(window.board._hit_selection_action(style_pt, pad=8.0), "style")
            btn_style, inside_style, _ = window._air_button_at_board_point(style_pt)
            self.assertIsNotNone(btn_style)
            self.assertTrue(inside_style)
            btn_style.click()
            self.assertTrue(window.board._selection_style_open)

            # Render mini style strip across all 3 themes + Aero
            for theme_name in ("goodnotes_light", "apple_dark", "notion_dark"):
                window._set_ui_theme(theme_name)
                window.board.aero_glass = True
                window.board.update()
                self.app.processEvents()

            open_rects = window.board._selection_action_rects()
            self.assertIn("color:#EF4444", open_rects)
            self.assertIn("width_down", open_rects)
            self.assertIn("width_up", open_rects)

            red_pt = (open_rects["color:#EF4444"].center().x(), open_rects["color:#EF4444"].center().y())
            self.assertEqual(window.board._hit_selection_action(red_pt, pad=8.0), "color:#EF4444")
            btn_red, _, _ = window._air_button_at_board_point(red_pt)
            btn_red.click()
            self.assertEqual(window.drawing.strokes[-1].color, "#EF4444")

            w_up_pt = (open_rects["width_up"].center().x(), open_rects["width_up"].center().y())
            w_dn_pt = (open_rects["width_down"].center().x(), open_rects["width_down"].center().y())
            self.assertEqual(window.board._hit_selection_action(w_up_pt, pad=8.0), "width_up")
            self.assertEqual(window.board._hit_selection_action(w_dn_pt, pad=8.0), "width_down")
            btn_up, _, _ = window._air_button_at_board_point(w_up_pt)
            btn_up.click()
            self.assertEqual(window.drawing.strokes[-1].width, 14)
            btn_dn, _, _ = window._air_button_at_board_point(w_dn_pt)
            btn_dn.click()
            self.assertEqual(window.drawing.strokes[-1].width, 12)

            # Finishing selection automatically closes style strip
            window._finish_stroke_selection()
            self.assertFalse(window.board._selection_style_open)
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
