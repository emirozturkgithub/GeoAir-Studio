from importlib.util import find_spec
import json
import os
from pathlib import Path
import tempfile
from threading import Event
import types
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from geoair.camera import Camera, CameraEngine, CameraFormat, backend_id
from geoair.config import BOARD_SIZE
from geoair.drawing import MAX_DOCUMENT_POINTS, Sample, StrokeEngine
from geoair.gestures import PenEvent
from geoair.mailbox import LatestFrame, Observations
from geoair.math_engine import MathCoordinateSystem, extract_roi_bw_image, render_handwriting_roi_bw
from geoair.observations import HandObservation
from geoair.pages import PageManager
from geoair.settings import save_settings


class MediumLowCoreTests(unittest.TestCase):
    def test_replace_strokes_silent_history_weight_and_empty_revision(self):
        drawing = StrokeEngine()
        added = drawing.add_graph_strokes(
            [[(10.0, 20.0), (50.0, 60.0)], [(70.0, 80.0), (90.0, 100.0)]],
            label="f(x) = a/x",
            label_point=(100.0, 100.0),
            key_points=[((40.0, 40.0), "K", "root")],
        )
        self.assertEqual(len(added), 3)
        gid = added[0].graph_id
        self.assertIsNotNone(gid)
        self.assertTrue(all(s.graph_id == gid for s in added))
        self.assertEqual(drawing.history_weight, sum(act.weight for act in drawing.history))

        # Replacing with more points updates history_weight exactly
        uids = [s.uid for s in added]
        added2 = drawing.replace_strokes_silent(
            uids,
            [[(float(i), float(i)) for i in range(10)]],
            label="f(x) = 2/x",
            graph_id=gid,
        )
        self.assertEqual(drawing.history_weight, sum(act.weight for act in drawing.history))

        # Replacing with empty branches strips old strokes AND increments revision so cache clears
        rev_before = drawing.revision
        added3 = drawing.replace_strokes_silent(
            [s.uid for s in added2],
            [],
            label="f(x) = 2/x",
            graph_id=gid,
        )
        self.assertEqual(added3, [])
        self.assertEqual(len(drawing.strokes), 0)
        self.assertGreater(drawing.revision, rev_before)
        self.assertEqual(drawing.history_weight, sum(act.weight for act in drawing.history))

    def test_symmetry_limit_clears_active_and_mirrors_smart_shapes(self):
        drawing = StrokeEngine()
        drawing.symmetry = True

        # Fill close to MAX_DOCUMENT_POINTS leaving room for only 6 total points (3 per side)
        drawing.add_graph_strokes([[(float(i), 10.0) for i in range(MAX_DOCUMENT_POINTS - 6)]])
        drawing.handle(PenEvent("begin", 1, (100.0, 100.0), 0.18), 0.30)
        drawing.handle(PenEvent("point", 2, (110.0, 100.0), 0.18), 0.30)
        drawing.handle(PenEvent("point", 3, (120.0, 100.0), 0.18), 0.30)
        # Hitting halved capacity auto-finishes cleanly with no stuck active stroke
        self.assertIsNone(drawing.active)
        self.assertLessEqual(drawing.point_count, MAX_DOCUMENT_POINTS)

        # Explicitly force finish overflow: active must be cleared (no phantom stroke)
        drawing2 = StrokeEngine()
        drawing2.symmetry = True
        drawing2.add_graph_strokes([[(float(i), 10.0) for i in range(MAX_DOCUMENT_POINTS - 4)]])
        drawing2.handle(PenEvent("begin", 10, (100.0, 100.0), 0.18), 0.30)
        drawing2.active.append(Sample((110.0, 100.0), 20, 0.18))
        drawing2.active.append(Sample((120.0, 100.0), 30, 0.18))
        self.assertFalse(drawing2.finish())
        self.assertIsNone(drawing2.active)

        # Smart shapes + symmetry emits mirrored recognized shape pair
        drawing3 = StrokeEngine()
        drawing3.symmetry = True
        drawing3.smart_shapes = True
        drawing3.handle(PenEvent("begin", 0, (120.0, 200.0), 0.18), 0.30)
        for step in range(1, 12):
            drawing3.handle(PenEvent("point", step * 10_000_000, (120.0 + step * 18.0, 200.0), 0.18), 0.30)
        self.assertTrue(drawing3.finish())
        self.assertEqual(len(drawing3.strokes), 2)
        self.assertIsNotNone(drawing3.strokes[0].shape)
        self.assertEqual(drawing3.strokes[0].shape, drawing3.strokes[1].shape)
        self.assertAlmostEqual(
            drawing3.strokes[0].samples[0].point[0] + drawing3.strokes[1].samples[0].point[0],
            BOARD_SIZE[0],
            places=1,
        )

    def test_save_settings_catches_oserror_and_cleans_tmp(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "geoair_settings.json"
            with patch.object(Path, "replace", side_effect=PermissionError("locked")):
                self.assertFalse(save_settings({"a": 1}, cfg))
            self.assertFalse(cfg.with_suffix(".tmp").exists())

    def test_erase_removes_uid_from_selected_uids(self):
        drawing = StrokeEngine()
        drawing.handle(PenEvent("begin", 1, (100.0, 100.0), 0.18), 0.30)
        drawing.handle(PenEvent("point", 2, (200.0, 100.0), 0.18), 0.30)
        drawing.finish()
        drawing.handle(PenEvent("begin", 3, (100.0, 300.0), 0.18), 0.30)
        drawing.handle(PenEvent("point", 4, (200.0, 300.0), 0.18), 0.30)
        drawing.finish()
        s1, s2 = drawing.strokes
        drawing.selected_uids = {s1.uid, s2.uid}
        drawing.tool = "eraser"
        drawing.eraser_mode = "stroke"
        drawing.handle(PenEvent("begin", 5, (150.0, 100.0), None), 0.30)
        drawing.finish()
        self.assertEqual(drawing.selected_uids, {s2.uid})

    def test_camera_backend_fallback_and_single_release_on_failure(self):
        fake_cv = types.SimpleNamespace(CAP_DSHOW=700, CAP_MSMF=1400, CAP_ANY=0)
        self.assertEqual(backend_id(fake_cv, "UNKNOWN"), 0)

        release_counts = []

        class FailingCap:
            def __init__(self):
                self.count = 0

            def isOpened(self):
                return False

            def release(self):
                self.count += 1
                release_counts.append(self.count)

        fake_cv.VideoCapture = lambda *_args: FailingCap()
        fake_cv.CAP_PROP_BUFFERSIZE = 38
        fake_cv.CAP_PROP_FRAME_WIDTH = 3
        fake_cv.CAP_PROP_FRAME_HEIGHT = 4
        fake_cv.CAP_PROP_FPS = 5

        eng = CameraEngine(Camera(0, "MSMF"), CameraFormat((640, 480), 30.0), msmf_retry_delay=0.0)
        with patch.dict("sys.modules", {"cv2": fake_cv}):
            with self.assertRaises(OSError):
                next(eng.capture(Event(), lambda *_: None))
        # Every failing VideoCapture was released once, never double-released
        self.assertTrue(all(c == 1 for c in release_counts))


@unittest.skipUnless(find_spec("PySide6") is not None, "PySide6-Essentials kurulu değil.")
class MediumLowQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_dark_ink_ocr_extraction_and_text_stroke_rendering(self):
        from geoair.raster import RasterCache

        # Dark ink (#0f172a) must NOT produce 0 pixels
        drawing = StrokeEngine()
        drawing.color = "#0f172a"
        drawing.width = 5
        drawing.handle(PenEvent("begin", 0, (120.0, 120.0), None), 0.30)
        drawing.handle(PenEvent("point", 10_000_000, (240.0, 180.0), None), 0.30)
        drawing.finish()
        cache = RasterCache()
        cache.update(drawing)
        bw = extract_roi_bw_image(cache.static, (100.0, 100.0, 260.0, 200.0))
        self.assertTrue((bw < 128).any())

        # Text stroke rendered in render_handwriting_roi_bw must also produce ink pixels
        drawing_txt = StrokeEngine()
        s_txt = drawing_txt.add_text_stroke("x^2 + 1", (150.0, 150.0), color="#0f172a", font_size=28)
        self.assertIsNotNone(s_txt)
        bw_txt = render_handwriting_roi_bw(drawing_txt.strokes, s_txt.bounds)
        self.assertTrue((bw_txt < 128).any())

    def test_raster_cache_ignores_guide_scale_when_guide_is_none(self):
        from geoair.raster import RasterCache

        drawing = StrokeEngine()
        cache = RasterCache()
        cache.update(drawing, guide="none", guide_scale=1.0, show_unit_circle_angles=True)
        rebuilds = cache.static_rebuilds
        cache.update(drawing, guide="none", guide_scale=2.0, show_unit_circle_angles=False)
        self.assertEqual(cache.static_rebuilds, rebuilds)

    def test_board_focus_curtain_hides_measurements_and_skeleton_uses_active_margin(self):
        from PySide6.QtGui import QPainter
        from geoair.board import Board
        from geoair.telemetry import Telemetry

        drawing = StrokeEngine()
        drawing.tool = "shape"
        drawing.shape = "line"
        drawing.color = "#ef4444"
        drawing.handle(PenEvent("begin", 0, (300.0, 520.0), None), 0.30)
        drawing.handle(PenEvent("point", 10_000_000, (600.0, 520.0), None), 0.30)
        drawing.finish()

        board = Board(drawing, Telemetry())
        board.resize(1280, 720)
        board.show_measurements = True
        board.curtain_y = 200.0
        board.set_focus_overlay_mode("curtain")

        # Verify paintEvent order calls _paint_measurements before _paint_focus_overlay
        order = []
        with patch.object(board, "_paint_measurements", side_effect=lambda _p: order.append("meas")), patch.object(
            board, "_paint_focus_overlay", side_effect=lambda _p: order.append("focus")
        ):
            board.grab()
        self.assertEqual(order, ["meas", "focus"])

        # Active margin must remap skeleton fingertip landmark to board edge (x=0 when raw_x == margin)
        board.set_focus_overlay_mode("none")
        board.mirror = False
        board.active_margin = 0.15
        pts = [(0.5, 0.5)] * 21
        pts[8] = (0.15, 0.5)
        board.observation = HandObservation(1_000_000, BOARD_SIZE, tuple(pts))
        drawn_ellipses = []

        class SpyPainter(QPainter):
            def drawEllipse(self, center, *args, **kwargs):
                drawn_ellipses.append((float(center.x()), float(center.y())))
                super().drawEllipse(center, *args, **kwargs)

        with patch("geoair.board.QPainter", SpyPainter):
            board.grab()
        # Index tip (#8) must project near x=0.0 instead of x=0.15*1280=192
        self.assertTrue(any(x < 5.0 and abs(y - 360.0) < 5.0 for x, y in drawn_ellipses))
        board.close()

    def test_corrupt_profile_debounced_save_dialogs_onboarding_and_resample(self):
        from PySide6.QtGui import QImage
        from PySide6.QtWidgets import QApplication, QMessageBox
        from geoair.ui import MainWindow

        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "geoair_settings.json"
            cfg.write_text(json.dumps({"profile": ["bad_list"], "ui_theme": "apple_dark"}), encoding="utf-8")

            window = MainWindow(auto_scan=False, settings_path=cfg)
            try:
                self.assertEqual(window.profile.name, "Balanced")
                window.resize(1280, 760)
                window.show()
                self.app.processEvents()

                # Nested _dialog_open counter + deferred autosave recovery
                window._dialog_open = True
                window._dialog_open = True
                self.assertTrue(window._dialog_open)
                window._dialog_open = False
                self.assertTrue(window._dialog_open)

                autosave_file = Path(td) / "autosave_recovery.geoair"
                pm = PageManager()
                eng = StrokeEngine()
                eng.handle(PenEvent("begin", 1, (100.0, 100.0), None), 0.30)
                eng.handle(PenEvent("point", 2, (200.0, 200.0), None), 0.30)
                eng.finish()
                pm.pages[0].strokes = list(eng.strokes)
                from geoair.autosave import write_autosave

                write_autosave(autosave_file, pm.pages)
                with patch.object(QMessageBox, "question") as mock_q:
                    window._check_autosave_recovery()
                    mock_q.assert_not_called()
                self.assertTrue(window._pending_autosave_recovery)
                window._dialog_open = False
                self.assertFalse(window._dialog_open)

                # Equation panel stays raised above onboarding card on resize
                window.equation_panel.show()
                window.onboarding_card.show()
                window.resize(1200, 720)
                self.app.processEvents()
                kids = window.board.children()
                self.assertGreater(kids.index(window.equation_panel), kids.index(window.onboarding_card))

                # _plot_equation dismisses onboarding and graph_id preserves multi-branch 1/x on Undo/Redo
                window._plot_equation("1/x")
                self.assertTrue(window._onboarding_dismissed)
                self.assertFalse(window.onboarding_card.isVisible())
                self.assertEqual(len(window.drawing.strokes), 2)
                self.assertEqual(len(window.equation_panel._entries[0]["stroke_uids"]), 2)
                window._undo()
                self.assertEqual(len(window.equation_panel._entries), 0)
                window._redo()
                self.assertEqual(len(window.equation_panel._entries), 1)
                self.assertEqual(len(window.equation_panel._entries[0]["stroke_uids"]), 2)

                # _set_guide_scale resamples existing graphs & debounces settings save
                before_pts = list(window.drawing.strokes[0].samples)
                with patch("geoair.ui.save_settings") as mock_save:
                    window._set_guide_scale(2.0, debounce_save=True)
                    mock_save.assert_not_called()
                    self.assertTrue(window._settings_save_timer.isActive())
                after_pts = list(window.drawing.strokes[0].samples)
                self.assertNotEqual(before_pts, after_pts)

                # Clipboard image paste dismisses onboarding & enables/syncs bg image controls across page switch
                qimg = QImage(100, 80, QImage.Format.Format_RGBA8888)
                qimg.fill(0xFF336699)
                window.onboarding_card.show()
                window._onboarding_dismissed = False
                fake_cb = types.SimpleNamespace(image=lambda: qimg, mimeData=lambda: None)
                with patch.object(QApplication, "clipboard", return_value=fake_cb):
                    window._paste_from_clipboard()
                self.assertTrue(window._onboarding_dismissed)
                self.assertTrue(window.btn_edit_bg_image.isEnabled())
                self.assertTrue(window.bg_scale_slider.isEnabled())
                window._add_page()
                self.assertFalse(window.btn_edit_bg_image.isEnabled())
                window._prev_page()
                self.assertTrue(window.btn_edit_bg_image.isEnabled())

                # _request_clear uses reusable _clear_arm_timer
                window._request_clear()
                self.assertTrue(window._clear_armed)
                self.assertTrue(window._clear_arm_timer.isActive())
                window._disarm_clear()
                self.assertFalse(window._clear_arm_timer.isActive())
            finally:
                # Close flushes pending debounced settings timer
                window.close()
            self.assertIn("guide_scale", json.loads(cfg.read_text(encoding="utf-8")))

    def test_end_to_end_hand_pinch_draws_ink_after_camera_start_and_palm_eraser(self):
        from PySide6.QtGui import QColor
        from geoair.ui import MainWindow

        def _open_palm(ms: int, cx: float = 0.5, cy: float = 0.5) -> HandObservation:
            pts = [(cx, cy)] * 21
            pts[0] = (cx, cy + 0.30)
            pts[9] = (cx, cy)
            pts[5] = (cx - 0.08, cy + 0.02)
            pts[17] = (cx + 0.08, cy + 0.04)
            pts[3] = (cx - 0.12, cy + 0.14)
            pts[4] = (cx - 0.22, cy + 0.02)
            pts[6], pts[8] = (cx - 0.08, cy - 0.14), (cx - 0.08, cy - 0.30)
            pts[10], pts[12] = (cx, cy - 0.16), (cx, cy - 0.32)
            pts[14], pts[16] = (cx + 0.06, cy - 0.14), (cx + 0.06, cy - 0.28)
            pts[18], pts[20] = (cx + 0.12, cy - 0.08), (cx + 0.14, cy - 0.20)
            return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))

        def _pinch(ms: int, x: float, y: float, gap: float) -> HandObservation:
            pts = [(x, y + 0.08)] * 21
            pts[0] = (x, y + 0.24)
            pts[5] = (x - 0.04, y + 0.06)
            pts[9] = (x, y + 0.06)
            pts[13] = (x + 0.04, y + 0.07)
            pts[17] = (x + 0.08, y + 0.08)
            pts[4] = (x - gap * 0.5, y)
            pts[8] = (x + gap * 0.5, y)
            pts[12] = (x + 0.01, y + 0.16)
            pts[16] = (x + 0.04, y + 0.17)
            pts[20] = (x + 0.07, y + 0.18)
            return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))

        class FakeSession:
            def __init__(self, camera, *_args, **_kwargs):
                self.camera = camera
                self.frames = LatestFrame()
                self.output = Observations()
                self.actual = CameraFormat(BOARD_SIZE, 30.0, backend="MSMF")
                self._alive = True

            @property
            def alive(self):
                return self._alive

            def start(self):
                pass

            def status(self):
                return self.actual, None

            def set_dominant_hand(self, *_args, **_kwargs):
                pass

            def tracked_frame(self, _t=None):
                return None

            def shutdown(self):
                self._alive = False

            def join(self, _timeout=None):
                return True

        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "geoair_settings.json"
            # Reproduce exact blocked user setup: pointer_only + palm_eraser=True + pinch thresholds
            cfg.write_text(
                json.dumps(
                    {
                        "input_mode": "pointer_only",
                        "palm_eraser": True,
                        "pinch_start": 0.34,
                        "pinch_end": 0.45,
                        "mirror": False,
                        "gesture_mode": "pinch",
                        "ui_theme": "apple_dark",
                    }
                ),
                encoding="utf-8",
            )
            window = MainWindow(pipeline_factory=FakeSession, auto_scan=False, settings_path=cfg)
            try:
                window.resize(1280, 760)
                window.show()
                self.app.processEvents()
                window.camera_select.addItem("Test Cam", Camera(0, "MSMF"))
                window._start_camera()
                self.assertEqual(window.input_mode, "hybrid")
                self.assertTrue(window._air_control_enabled)
                window.accept_from = 0

                # 1. Trigger palm eraser with open palm back-and-forth wipe
                for i, cx in enumerate((0.35, 0.42, 0.35, 0.35)):
                    window.session.output.publish(_open_palm(100 + i * 30, cx=cx, cy=0.50))
                    window._tick()
                self.assertTrue(window.gesture.palm_erasing)

                # 2. Switch to tight pinch moving across the board (past 150ms cooldown)
                for step, ms in enumerate((260, 290, 460, 500, 540, 580, 620, 660)):
                    x_pos = 0.35 + step * 0.035
                    window.session.output.publish(_pinch(ms, x_pos, 0.50, gap=0.006))
                    window._tick()

                # 3. Release fingers clearly to commit stroke
                for ms in (700, 740, 780):
                    window.session.output.publish(_open_palm(ms, cx=0.60, cy=0.50))
                    window._tick()

                self.assertGreaterEqual(len(window.drawing.strokes), 1)
                self.assertGreater(
                    abs(
                        window.drawing.strokes[-1].samples[-1].point[0]
                        - window.drawing.strokes[-1].samples[0].point[0]
                    ),
                    80.0,
                )

                # Verify stroke ink is rendered on Board pixels
                window.board.resize(BOARD_SIZE[0], BOARD_SIZE[1])
                img = window.board.grab().toImage()
                bg = QColor("#0d0f13")
                ink_hits = sum(
                    1
                    for x in range(480, 820, 4)
                    for y in range(340, 380, 2)
                    if img.pixelColor(x, y) != bg
                )
                self.assertGreater(ink_hits, 0)
            finally:
                if window.session is not None:
                    window.session.shutdown()
                window.close()


if __name__ == "__main__":
    unittest.main()
