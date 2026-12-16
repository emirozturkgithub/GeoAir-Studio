from importlib.util import find_spec
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from geoair.config import BOARD_SIZE
from geoair.drawing import StrokeEngine
from geoair.gestures import GestureEngine, PALM_ERASER_JUMP_LIMIT, PenEvent
from geoair.observations import HandObservation


def _open_palm_obs(ms: int, cx: float = 0.5, cy: float = 0.5) -> HandObservation:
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


class PalmEraserSmoothingAndJumpTests(unittest.TestCase):
    def test_palm_cursor_is_smoothed_and_jump_restarts_without_gap_erasing(self):
        engine = GestureEngine(mirror=False, palm_eraser=True)
        strokes = StrokeEngine()
        strokes.eraser_radius = 18

        # Draw 3 strokes: left (x=256), middle gap (x=512), right (x=768)
        for idx, sx in enumerate((256.0, 512.0, 768.0)):
            t0 = (idx + 1) * 1_000_000
            strokes.handle(PenEvent("begin", t0, (sx, 340.0), 0.18), 0.28)
            strokes.handle(PenEvent("point", t0 + 10_000, (sx, 380.0), 0.18), 0.28)
            strokes.handle(PenEvent("end", t0 + 20_000, (sx, 380.0), 0.18), 0.28)
        self.assertEqual(len(strokes.strokes), 3)

        # Trigger palm eraser around cx=0.20 (x=256) with a back-and-forth wipe
        emitted = []
        for i, cx in enumerate((0.20, 0.14, 0.20)):
            emitted.extend(engine.update(_open_palm_obs(100 + i * 30, cx=cx, cy=0.50)))
        self.assertTrue(engine.palm_erasing)
        self.assertEqual(emitted[-1].kind, "begin")
        self.assertTrue(emitted[-1].eraser)

        # Small jittery step (+30 px) should be smoothed by OneEuroFilter (not raw jump)
        step_evs = engine.update(_open_palm_obs(220, cx=0.20 + 30.0 / BOARD_SIZE[0], cy=0.50))
        self.assertEqual([e.kind for e in step_evs], ["point"])
        raw_x = (0.20 + 30.0 / BOARD_SIZE[0]) * BOARD_SIZE[0]
        self.assertGreater(step_evs[0].point[0], 256.0)
        self.assertLess(step_evs[0].point[0], raw_x)
        emitted.extend(step_evs)

        # Large sudden jump (+500 px > PALM_ERASER_JUMP_LIMIT) across the middle stroke at x=512
        jump_cx = 0.60  # 768 px
        self.assertGreater(abs(jump_cx * BOARD_SIZE[0] - raw_x), PALM_ERASER_JUMP_LIMIT)
        jump_evs = engine.update(_open_palm_obs(250, cx=jump_cx, cy=0.50))
        self.assertEqual([e.kind for e in jump_evs], ["end", "begin"])
        self.assertTrue(all(e.eraser for e in jump_evs))
        emitted.extend(jump_evs)

        # Apply all emitted palm eraser events using exact eraser tool without sweeping the gap
        prev_tool = strokes.tool
        strokes.tool = "eraser"
        try:
            for ev in emitted:
                strokes.handle(ev, engine.thresholds[0])
            strokes.handle(PenEvent("end", 300_000_000, eraser=True), engine.thresholds[0])
        finally:
            strokes.tool = prev_tool

        # Left (256) and right (768) strokes erased, while middle stroke at x=512 MUST survive!
        remaining_xs = [round(s.samples[0].point[0]) for s in strokes.strokes]
        self.assertEqual(remaining_xs, [512])

    def test_palm_eraser_fast_sweep_capsule_erases_intermediate_short_strokes(self):
        self.assertGreaterEqual(PALM_ERASER_JUMP_LIMIT, 200.0)
        for mode in ("area", "stroke"):
            with self.subTest(eraser_mode=mode):
                engine = GestureEngine(mirror=False, palm_eraser=True)
                strokes = StrokeEngine()
                strokes.eraser_mode = mode
                strokes.eraser_radius = 38

                # 3 short 2-point strokes along a fast sweep path
                for idx, sx in enumerate((300.0, 380.0, 440.0)):
                    t0 = (idx + 1) * 1_000_000
                    strokes.handle(PenEvent("begin", t0, (sx, 345.0), 0.18), 0.28)
                    strokes.handle(PenEvent("point", t0 + 10_000, (sx, 375.0), 0.18), 0.28)
                    strokes.handle(PenEvent("end", t0 + 20_000, (sx, 375.0), 0.18), 0.28)
                self.assertEqual(len(strokes.strokes), 3)

                emitted = []
                for i, px in enumerate((260.0, 190.0, 260.0)):
                    emitted.extend(engine.update(_open_palm_obs(100 + i * 30, cx=px / BOARD_SIZE[0], cy=0.50)))
                self.assertTrue(engine.palm_erasing)

                # Fast sweep (+160 px, +120 px — both < PALM_ERASER_JUMP_LIMIT) must NOT split or skip
                step1 = engine.update(_open_palm_obs(220, cx=420.0 / BOARD_SIZE[0], cy=0.50))
                step2 = engine.update(_open_palm_obs(250, cx=540.0 / BOARD_SIZE[0], cy=0.50))
                self.assertEqual([e.kind for e in step1], ["point"])
                self.assertEqual([e.kind for e in step2], ["point"])
                emitted.extend(step1)
                emitted.extend(step2)

                prev_tool = strokes.tool
                strokes.tool = "eraser"
                try:
                    for ev in emitted:
                        strokes.handle(ev, engine.thresholds[0])
                    strokes.handle(PenEvent("end", 300_000_000, eraser=True), engine.thresholds[0])
                finally:
                    strokes.tool = prev_tool

                self.assertEqual(strokes.strokes, [])


@unittest.skipUnless(find_spec("PySide6"), "PySide6-Essentials kurulu değil.")
class PalmEraserRadiusAndCursorUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_palm_eraser_follows_user_eraser_radius_1to1_without_floor(self):
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.drawing.tool = "pen"
            window.drawing.width = 4
            window.drawing.eraser_radius = 17

            # Stroke 1 at (300, 300); Stroke 2 at 30 px away (> 17 + 2 = 19 px -> preserved at r=17);
            # Stroke 3 at 55 px away (> 42 + 2 = 44 px -> preserved even after slider raised to 42).
            for idx, sy in enumerate((300.0, 330.0, 355.0)):
                t0 = (idx * 3 + 1) * 1_000_000
                window.drawing.handle(PenEvent("begin", t0, (280.0, sy), 0.18), 0.28)
                window.drawing.handle(PenEvent("point", t0 + 1_000_000, (320.0, sy), 0.18), 0.28)
                window.drawing.handle(PenEvent("end", t0 + 2_000_000, (320.0, sy), 0.18), 0.28)
            self.assertEqual(len(window.drawing.strokes), 3)

            # At r=17, palm eraser uses exact 17 px (no forced 38 px floor) -> only Stroke 1 erased
            window._handle_drawing_event(PenEvent("begin", 12_000_000, (300.0, 300.0), eraser=True))
            self.assertEqual(window.drawing.eraser_radius, 17)
            self.assertEqual(window.drawing.tool, "pen")
            self.assertTrue(window.board.palm_erasing)
            self.assertEqual(window.board.effective_eraser_radius, 17.0)
            self.assertEqual(len(window.drawing.strokes), 2)
            self.assertEqual([round(s.samples[0].point[1]) for s in window.drawing.strokes], [330, 355])

            # Increasing eraser slider while palm erasing updates BOTH ring and erase area immediately 1:1
            window._set_eraser_radius(42)
            self.assertEqual(window.drawing.eraser_radius, 42)
            self.assertEqual(window.board.effective_eraser_radius, 42.0)
            window._handle_drawing_event(PenEvent("point", 13_000_000, (300.0, 300.0), eraser=True))
            self.assertEqual(len(window.drawing.strokes), 1)
            self.assertAlmostEqual(window.drawing.strokes[0].samples[0].point[1], 355.0)

            # Shrinking eraser slider updates ring immediately 1:1 (below 34/38 px)
            window._set_eraser_radius(12)
            self.assertEqual(window.drawing.eraser_radius, 12)
            self.assertEqual(window.board.effective_eraser_radius, 12.0)

            window._handle_drawing_event(PenEvent("end", 14_000_000, eraser=True))
            self.assertFalse(window.board.palm_erasing)
            self.assertIsNone(window.board.effective_eraser_radius)
        finally:
            window.close()

    def test_draw_cursor_and_board_render_exact_eraser_ring_during_palm_erase(self):
        from PySide6.QtGui import QImage, QPainter
        from geoair.board import Board
        from geoair.raster import draw_cursor
        from geoair.telemetry import Telemetry

        drawing = StrokeEngine()
        drawing.tool = "pen"
        drawing.eraser_radius = 18

        class SpyPainter(QPainter):
            def __init__(self, target):
                super().__init__(target)
                self.ellipse_radii = []

            def drawEllipse(self, center, rx, ry=None):
                if ry is not None:
                    self.ellipse_radii.append((float(rx), float(ry)))
                super().drawEllipse(center, rx, ry)

        img = QImage(120, 120, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        painter = SpyPainter(img)
        try:
            draw_cursor(
                painter,
                (60.0, 60.0),
                drawing,
                active=True,
                force_eraser=True,
                eraser_radius=18.0,
            )
        finally:
            painter.end()

        self.assertIn((18.0, 18.0), painter.ellipse_radii)
        self.assertNotIn((34.0, 34.0), painter.ellipse_radii)

        # Also verify Board paints the ring around cursor at effective_eraser_radius=19
        board = Board(drawing, Telemetry())
        board.resize(BOARD_SIZE[0], BOARD_SIZE[1])
        board.set_board_mode("pip_board")
        board.cursor = (400.0, 300.0)
        board.palm_erasing = True
        board.effective_eraser_radius = 19.0
        board.drawing_active = True
        rendered = board.grab().toImage()
        ring_px = rendered.pixelColor(419, 300)
        far_px = rendered.pixelColor(435, 300)
        # Orange ring (#f97316 -> high red channel) at r=19, clean board background at r=35
        self.assertGreater(ring_px.red(), 160)
        self.assertLess(far_px.red(), 40)
        board.close()
