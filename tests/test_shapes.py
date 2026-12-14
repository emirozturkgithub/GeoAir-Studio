from importlib.util import find_spec
from math import cos, pi, sin
import os
from types import SimpleNamespace
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from geoair.drawing import StrokeEngine
from geoair.gestures import PenEvent
from geoair.shapes import recognize_shape


def _sample_polyline(vertices, steps_per_edge=8, close=True):
    pts = []
    count = len(vertices) if close else len(vertices) - 1
    for i in range(count):
        a = vertices[i]
        b = vertices[(i + 1) % len(vertices)]
        for s in range(steps_per_edge):
            t = s / steps_per_edge
            pts.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    pts.append(vertices[0] if close else vertices[-1])
    return pts


def _sample_ellipse(cx, cy, rx, ry, steps=48):
    return [(cx + rx * cos(2 * pi * i / steps), cy + ry * sin(2 * pi * i / steps)) for i in range(steps + 1)]


class SmartShapeRecognitionTests(unittest.TestCase):
    def test_recognizes_shapes_in_16_9_and_4_3_isotropic_spaces(self):
        for aspect in (16 / 9, 4 / 3):
            # Diagonal line
            diag = [(0.1 + 0.04 * i / aspect, 0.2 + 0.03 * i) for i in range(10)]
            res_diag = recognize_shape(diag, aspect_ratio=aspect)
            self.assertIsNotNone(res_diag)
            self.assertEqual(res_diag.kind, "line")

            # Horizontal line within +-5 degrees snaps to exact horizontal
            horiz = [(0.1 + 0.04 * i / aspect, 0.5 + 0.002 * i) for i in range(10)]
            res_h = recognize_shape(horiz, aspect_ratio=aspect)
            self.assertEqual(res_h.kind, "line")
            self.assertAlmostEqual(res_h.points[0][1], res_h.points[1][1])

            # Vertical line within +-5 degrees snaps to exact vertical
            vert = [(0.5 + 0.001 * i / aspect, 0.1 + 0.05 * i) for i in range(10)]
            res_v = recognize_shape(vert, aspect_ratio=aspect)
            self.assertEqual(res_v.kind, "line")
            self.assertAlmostEqual(res_v.points[0][0], res_v.points[1][0])

            # Triangle
            tri_pts = _sample_polyline(
                [(0.5, 0.2), (0.5 + 0.2 / aspect, 0.6), (0.5 - 0.2 / aspect, 0.6)],
                steps_per_edge=10,
            )
            self.assertEqual(recognize_shape(tri_pts, aspect_ratio=aspect).kind, "triangle")

            # Visual square in normalized space must stay "square" (not "rect")
            side = 0.24
            dx = side / (2 * aspect)
            dy = side / 2
            sq_pts = _sample_polyline(
                [(0.5 - dx, 0.5 - dy), (0.5 + dx, 0.5 - dy), (0.5 + dx, 0.5 + dy), (0.5 - dx, 0.5 + dy)],
                steps_per_edge=8,
            )
            self.assertEqual(recognize_shape(sq_pts, aspect_ratio=aspect).kind, "square")

            # Wide rectangle
            rw = 0.44 / (2 * aspect)
            rh = 0.18 / 2
            rect_pts = _sample_polyline(
                [(0.5 - rw, 0.5 - rh), (0.5 + rw, 0.5 - rh), (0.5 + rw, 0.5 + rh), (0.5 - rw, 0.5 + rh)],
                steps_per_edge=8,
            )
            self.assertEqual(recognize_shape(rect_pts, aspect_ratio=aspect).kind, "rect")

            # Visual circle in normalized space must stay "circle" (not "ellipse")
            r = 0.16
            circ_pts = _sample_ellipse(0.5, 0.5, r / aspect, r)
            self.assertEqual(recognize_shape(circ_pts, aspect_ratio=aspect).kind, "circle")

            # Elongated ellipse
            ell_pts = _sample_ellipse(0.5, 0.5, 0.26 / aspect, 0.11)
            self.assertEqual(recognize_shape(ell_pts, aspect_ratio=aspect).kind, "ellipse")

    def test_open_letters_S_M_2_are_not_converted(self):
        s_letter = [
            (0.75, 0.15), (0.45, 0.12), (0.25, 0.22), (0.30, 0.40),
            (0.65, 0.52), (0.78, 0.68), (0.60, 0.85), (0.25, 0.82),
        ]
        m_letter = _sample_polyline(
            [(0.15, 0.85), (0.20, 0.18), (0.50, 0.58), (0.80, 0.18), (0.85, 0.85)],
            steps_per_edge=6,
            close=False,
        )
        two_digit = [
            (0.22, 0.30), (0.35, 0.16), (0.62, 0.16), (0.76, 0.28),
            (0.68, 0.48), (0.42, 0.68), (0.20, 0.85), (0.80, 0.85),
        ]
        for glyph in (s_letter, m_letter, two_digit):
            self.assertIsNone(recognize_shape(glyph, aspect_ratio=16 / 9))
            self.assertIsNone(recognize_shape(glyph, aspect_ratio=1.0))

    def test_smart_mode_manual_convert_single_step_undo_and_eraser(self):
        engine = StrokeEngine()
        engine.smart_shapes = True

        # Draw circle -> auto-converts in smart mode
        circ = _sample_ellipse(400.0, 300.0, 90.0, 90.0, steps=36)
        engine.handle(PenEvent("begin", 0, circ[0], 0.18), 0.28)
        for i, pt in enumerate(circ[1:], 1):
            engine.handle(PenEvent("point", i * 16_000_000, pt, 0.18), 0.28)
        engine.handle(PenEvent("end", len(circ) * 16_000_000, opening=True), 0.28)
        self.assertEqual(len(engine.strokes), 1)
        self.assertEqual(engine.strokes[0].shape, "ellipse")

        # Draw open 'M' in smart mode -> untouched freehand stroke
        m_pts = _sample_polyline([(100, 300), (120, 140), (200, 230), (280, 140), (300, 300)], 5, close=False)
        engine.handle(PenEvent("begin", 1_000_000_000, m_pts[0], 0.18), 0.28)
        for i, pt in enumerate(m_pts[1:], 1):
            engine.handle(PenEvent("point", 1_000_000_000 + i * 16_000_000, pt, 0.18), 0.28)
        engine.finish()
        self.assertIsNone(engine.strokes[-1].shape)

        # Undo removes M, 2nd Undo restores circle raw handwriting, 3rd Undo removes circle
        self.assertTrue(engine.undo())
        self.assertEqual(len(engine.strokes), 1)
        self.assertEqual(engine.strokes[0].shape, "ellipse")
        self.assertTrue(engine.undo())
        self.assertEqual(len(engine.strokes), 1)
        self.assertIsNone(engine.strokes[0].shape)
        self.assertEqual(len(engine.strokes[0].samples), len(circ))
        self.assertTrue(engine.undo())
        self.assertEqual(len(engine.strokes), 0)

        # Freehand mode + G conversion + 1-step Undo restores original freehand stroke
        engine.smart_shapes = False
        sq = _sample_polyline([(200, 200), (360, 200), (360, 360), (200, 360)], steps_per_edge=6)
        engine.handle(PenEvent("begin", 2_000_000_000, sq[0], 0.18), 0.28)
        for i, pt in enumerate(sq[1:], 1):
            engine.handle(PenEvent("point", 2_000_000_000 + i * 16_000_000, pt, 0.18), 0.28)
        engine.finish()
        raw_count = len(engine.strokes[0].samples)
        self.assertIsNone(engine.strokes[0].shape)

        recognized = engine.convert_last_stroke_to_shape(aspect_ratio=1.0)
        self.assertIsNotNone(recognized)
        self.assertEqual(recognized.kind, "square")
        self.assertEqual(engine.strokes[0].shape, "polygon")
        self.assertEqual(len(engine.strokes[0].samples), 4)

        # Single-step Undo restores original freehand stroke
        self.assertTrue(engine.undo())
        self.assertIsNone(engine.strokes[0].shape)
        self.assertEqual(len(engine.strokes[0].samples), raw_count)

        # Single-step Redo re-applies converted square
        self.assertTrue(engine.redo())
        self.assertEqual(engine.strokes[0].shape, "polygon")

        # Object-based eraser deletes converted square
        engine.tool = "eraser"
        engine.handle(PenEvent("begin", 3_000_000_000, (195.0, 260.0), 0.18), 0.28)
        engine.handle(PenEvent("point", 3_016_000_000, (210.0, 260.0), 0.18), 0.28)
        engine.finish()
        self.assertEqual(engine.strokes, [])

    def test_tilted_ellipses_recognized_at_various_angles(self):
        from math import radians

        for aspect in (16 / 9, 4 / 3):
            for deg in (15.0, 30.0, 45.0, 60.0):
                ang = radians(deg)
                ca, sa = cos(ang), sin(ang)
                pts = []
                for i in range(49):
                    t = 2 * pi * i / 48
                    lx, ly = 0.28 * cos(t), 0.11 * sin(t)
                    mx = 0.5 * aspect + lx * ca - ly * sa
                    my = 0.5 + lx * sa + ly * ca
                    pts.append((mx / aspect, my))
                res = recognize_shape(pts, aspect_ratio=aspect)
                self.assertIsNotNone(res, f"Tilted ellipse failed at {deg} deg, aspect {aspect}")
                self.assertEqual(res.kind, "ellipse")
                self.assertGreater(abs(res.angle), 0.1)


@unittest.skipUnless(find_spec("PySide6") and find_spec("numpy") and find_spec("cv2"),
                     "PySide6, NumPy veya OpenCV eksik.")
class StudioBoardAndThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_themes_popovers_and_board_modes_render(self):
        import numpy as np
        from geoair.board import BOARD_MODES, Board, apply_chroma_key, apply_lightboard
        from geoair.observations import HandObservation
        from geoair.telemetry import Telemetry
        from geoair.toolbar import AirToolbar, THEME_ORDER

        drawing, telemetry, toolbar = StrokeEngine(), Telemetry(), AirToolbar()
        board = Board(drawing, telemetry, toolbar)
        board.resize(640, 360)

        # Create green-screen frame with skin-colored hand in center
        bgr = np.zeros((240, 320, 3), dtype=np.uint8)
        bgr[:, :] = (35, 195, 35)  # bright green backdrop
        bgr[90:150, 130:190] = (140, 175, 220)  # skin tone hand region
        landmarks = tuple((0.45 + 0.005 * (i % 5), 0.45 + 0.005 * (i // 5)) for i in range(21))
        board.observation = HandObservation(1_000_000, (320, 240), landmarks)
        board.set_frame(SimpleNamespace(sequence=1, time_ns=1_000_000, pixels=bgr))
        board.cursor = (400.0, 260.0)

        # Verify Lightboard dims midtones and Chroma Key replaces green while preserving hand
        lb = apply_lightboard(bgr)
        self.assertLess(int(lb[:, :, 1].mean()), int(bgr[:, :, 1].mean()))
        ck = apply_chroma_key(bgr, "green", landmarks)
        self.assertLess(int(ck[10, 10, 1]), 60)  # green corner replaced with dark chalkboard
        self.assertGreater(int(ck[120, 160, 2]), 180)  # hand skin R channel preserved

        for theme in THEME_ORDER:
            toolbar.set_theme(theme)
            for mode in BOARD_MODES:
                board.set_board_mode(mode)
                for action in ("dock:pen", "dock:eraser", "dock:shape", "action:smart_shape", "dock:collapse", "dock:collapse"):
                    toolbar.apply(action, drawing)
                    board.grab()

        board.close()

    def test_static_cache_guides_and_single_step_undo(self):
        from geoair.raster import GUIDE_ORDER, RasterCache

        drawing = StrokeEngine()
        cache = RasterCache()
        self.assertEqual(cache.static_rebuilds, 0)

        for idx, guide in enumerate(GUIDE_ORDER[1:], 1):
            cache.update(drawing, guide=guide)
            self.assertEqual(cache.static_rebuilds, idx)
            # Repeated updates with unchanged guide/revision must NOT rebuild static cache
            cache.update(drawing, guide=guide)
            cache.update(drawing, guide=guide)
            self.assertEqual(cache.static_rebuilds, idx)

        # Incremental stroke append must NOT rebuild static cache
        active_guide = GUIDE_ORDER[-1]
        rebuilds_before = cache.static_rebuilds
        sq = _sample_polyline([(200, 200), (320, 200), (320, 320), (200, 320)], 5)
        drawing.handle(PenEvent("begin", 0, sq[0], 0.18), 0.28)
        for i, pt in enumerate(sq[1:], 1):
            drawing.handle(PenEvent("point", i * 16_000_000, pt, 0.18), 0.28)
        drawing.finish()
        cache.update(drawing, guide=active_guide)
        self.assertEqual(cache.static_rebuilds, rebuilds_before)

        # Converting to shape and undoing in 1 step rebuilds static cache once per revision change
        self.assertIsNotNone(drawing.convert_last_stroke_to_shape())
        cache.update(drawing, guide=active_guide)
        self.assertEqual(cache.static_rebuilds, rebuilds_before + 1)
        self.assertTrue(drawing.undo())
        cache.update(drawing, guide=active_guide)
        self.assertEqual(cache.static_rebuilds, rebuilds_before + 2)
