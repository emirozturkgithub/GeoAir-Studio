from importlib.util import find_spec
import os
import sys
from unittest.mock import patch
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from geoair.config import BOARD_SIZE
from geoair.drawing import StrokeEngine
from geoair.geometry import Fit
from geoair.gestures import PenEvent
from geoair.math_engine import (
    EquationParseError,
    MathCoordinateSystem,
    OcrResult,
    extract_roi_bw_image,
    parse_equation,
    recognize_equation_image,
    sample_equation,
)
from geoair.observations import HandObservation


class MathEngineCoreTests(unittest.TestCase):
    def test_math_engine_has_no_mediapipe_dependency(self):
        before = set(sys.modules)
        self.assertNotIn("mediapipe", {k.split(".")[0] for k in before if "geoair.math_engine" in k})
        coords = MathCoordinateSystem(BOARD_SIZE, (-10.0, 10.0))
        self.assertAlmostEqual(coords.pixels_per_unit, 64.0)
        self.assertEqual(coords.origin, (640.0, 360.0))
        bx, by = coords.math_to_board(2.5, -1.5)
        mx, my = coords.board_to_math(bx, by)
        self.assertAlmostEqual(mx, 2.5)
        self.assertAlmostEqual(my, -1.5)

    def test_safe_parser_expressions_and_latex(self):
        cases = (
            ("2x + 3", 2.0, 7.0),
            ("3sin(x)", 0.0, 0.0),
            ("(x+1)(x-2)", 3.0, 4.0),
            ("y = x^2 - 1", -3.0, 8.0),
            ("f(x) = e^x", 0.0, 1.0),
            (r"\frac{1}{x}", 2.0, 0.5),
            (r"\sqrt{x}", 9.0, 3.0),
            ("ln(x) + cos(0)", 1.0, 1.0),
            ("abs(-2x)", 2.5, 5.0),
        )
        for expr_str, x_val, expected in cases:
            parsed = parse_equation(expr_str)
            val = float(parsed.expr.subs(parsed.variable, x_val).evalf())
            self.assertAlmostEqual(val, expected, places=5, msg=f"Failed on {expr_str}")

    def test_parser_rejects_code_injection_and_unknown_symbols(self):
        bad_inputs = (
            "",
            "__import__('os').system('echo 1')",
            "eval('1+1')",
            "open('foo.txt')",
            "x.__class__",
            "lambda x: x",
            "x + z",
            "z = x + 1",
        )
        for bad in bad_inputs:
            with self.assertRaises(EquationParseError, msg=f"Should reject {bad!r}"):
                parse_equation(bad)

    def test_sampler_splits_asymptotes_for_reciprocal_and_tan(self):
        coords = MathCoordinateSystem(BOARD_SIZE, (-10.0, 10.0))

        # 1/x must split cleanly around x=0 with no cross-board jump
        branches_inv = sample_equation(parse_equation("1/x"), coords)
        self.assertEqual(len(branches_inv), 2)
        for branch in branches_inv:
            for a, b in zip(branch, branch[1:]):
                self.assertLess(abs(b[1] - a[1]), 400.0)

        # tan(x) over [-10, 10] crosses multiple pi/2 asymptotes cleanly
        branches_tan = sample_equation(parse_equation("tan(x)"), coords)
        self.assertGreaterEqual(len(branches_tan), 6)
        for branch in branches_tan:
            for a, b in zip(branch, branch[1:]):
                self.assertLess(abs(b[1] - a[1]), 400.0)

    def test_graph_strokes_single_undo_redo_erase_and_offline_ocr_fallback(self):
        coords = MathCoordinateSystem(BOARD_SIZE, (-10.0, 10.0))
        branches = sample_equation(parse_equation("1/x"), coords)
        drawing = StrokeEngine()
        drawing.add_graph_strokes(branches, label="y = 1/x", label_point=(720.0, 220.0))
        self.assertEqual(len(drawing.strokes), 2)
        self.assertTrue(drawing.undo())
        self.assertEqual(len(drawing.strokes), 0)
        self.assertTrue(drawing.redo())
        self.assertEqual(len(drawing.strokes), 2)

        # Erasing hits branch
        pt = drawing.strokes[0].samples[len(drawing.strokes[0].samples) // 2].point
        drawing.tool = "eraser"
        drawing.handle(PenEvent("begin", 10, pt, None), 0.30)
        drawing.handle(PenEvent("point", 20, (pt[0] + 4, pt[1]), None), 0.30)
        drawing.finish()
        self.assertLess(len(drawing.strokes), 2)

        with patch("geoair.math_engine.ocr.find_spec", return_value=None):
            import numpy as np

            img = np.full((64, 128), 255, dtype=np.uint8)
            img[20:40, 30:90] = 0
            res = recognize_equation_image(img)
            self.assertFalse(res.ok)
            self.assertIn("kurulu değil", res.message)


@unittest.skipUnless(find_spec("PySide6"), "PySide6-Essentials kurulu değil.")
class MathAndPointerQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_ocr_worker_qthread_and_roi_extraction(self):
        from geoair.math_engine.worker import OcrWorker
        from geoair.raster import RasterCache

        drawing = StrokeEngine()
        drawing.handle(PenEvent("begin", 0, (120.0, 120.0), None), 0.30)
        drawing.handle(PenEvent("point", 10_000_000, (220.0, 180.0), None), 0.30)
        drawing.finish()
        cache = RasterCache()
        cache.update(drawing)
        bw = extract_roi_bw_image(cache.static, (100.0, 100.0, 240.0, 200.0))
        self.assertTrue((bw < 128).any())

        seen = []
        worker = OcrWorker(bw, recognizer=lambda _: OcrResult("x^2 + 1", True, "ok"))
        worker.finished_ocr.connect(seen.append)
        worker.start()
        self.assertTrue(worker.wait(3000))
        self.app.processEvents()
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].text, "x^2 + 1")

    def test_pointer_only_draws_offline_toolbar_consumes_and_mutual_lock(self):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QMouseEvent, QPointingDevice, QTabletEvent
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False)
        try:
            window.resize(1280, 760)
            window.set_layout_mode("odak")
            window.show()
            self.app.processEvents()

            # Switch to "Yalnızca Fare/Kalem" with camera CLOSED
            window.input_mode_select.setCurrentIndex(1)
            self.assertEqual(window.input_mode, "pointer_only")

            win_fit = Fit.inside(BOARD_SIZE, (window.board.width(), window.board.height()))

            def send_mouse(kind, bx, by):
                wx = win_fit.x + bx * (win_fit.width / BOARD_SIZE[0])
                wy = win_fit.y + by * (win_fit.height / BOARD_SIZE[1])
                ev = QMouseEvent(
                    kind,
                    QPointF(wx, wy),
                    QPointF(wx, wy),
                    Qt.MouseButton.LeftButton,
                    Qt.MouseButton.LeftButton if kind != QMouseEvent.Type.MouseButtonRelease else Qt.MouseButton.NoButton,
                    Qt.KeyboardModifier.NoModifier,
                )
                if kind == QMouseEvent.Type.MouseButtonPress:
                    window.board.mousePressEvent(ev)
                elif kind == QMouseEvent.Type.MouseMove:
                    window.board.mouseMoveEvent(ev)
                else:
                    window.board.mouseReleaseEvent(ev)

            # 1. Click floating Odak undo/math button -> MUST be consumed, 0 strokes created
            math_btn = next(b for b in window.toolbar.dock_buttons if b.id == "action:math")
            send_mouse(QMouseEvent.Type.MouseButtonPress, *math_btn.rect.center)
            send_mouse(QMouseEvent.Type.MouseButtonRelease, *math_btn.rect.center)
            self.assertEqual(len(window.drawing.strokes), 0)
            self.assertTrue(window.equation_panel.isVisible())

            # Clicking inside EquationPanel itself must not touch board strokes
            p_ev = QMouseEvent(
                QMouseEvent.Type.MouseButtonPress,
                QPointF(10.0, 10.0),
                QPointF(10.0, 10.0),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
            window.equation_panel.mousePressEvent(p_ev)
            self.assertTrue(p_ev.isAccepted())
            self.assertEqual(len(window.drawing.strokes), 0)

            # 2. Direct mouse draw with camera OFF works immediately (no 1-Euro lag)
            send_mouse(QMouseEvent.Type.MouseButtonPress, 300.0, 200.0)
            send_mouse(QMouseEvent.Type.MouseMove, 450.0, 260.0)
            send_mouse(QMouseEvent.Type.MouseButtonRelease, 450.0, 260.0)
            self.assertEqual(len(window.drawing.strokes), 1)

            # 3. Plot equation from panel -> renders graph + enables axes guide
            window.equation_panel.input_edit.setText("x^2 - 4")
            window.equation_panel.plot_btn.click()
            self.assertGreaterEqual(len(window.drawing.strokes), 2)
            self.assertEqual(window.board.guide, "axes")

            # 4. Stylus eraser automatically erases and restores pen tool
            dev = QPointingDevice(
                "TestStylus",
                0,
                QPointingDevice.DeviceType.Stylus,
                QPointingDevice.PointerType.Eraser,
                QPointingDevice.Capability.Position,
                1,
                0,
            )
            bx, by = 375.0, 230.0
            wx = win_fit.x + bx * (win_fit.width / BOARD_SIZE[0])
            wy = win_fit.y + by * (win_fit.height / BOARD_SIZE[1])
            for t in (QTabletEvent.Type.TabletPress, QTabletEvent.Type.TabletMove, QTabletEvent.Type.TabletRelease):
                tev = QTabletEvent(
                    t,
                    dev,
                    QPointF(wx, wy),
                    QPointF(wx, wy),
                    0.8,
                    0,
                    0,
                    0.0,
                    0.0,
                    0.0,
                    Qt.KeyboardModifier.NoModifier,
                    Qt.MouseButton.LeftButton,
                    Qt.MouseButton.LeftButton,
                )
                window.board.tabletEvent(tev)
            self.assertEqual(window.drawing.tool, "pen")

            # 5. Hand stroke locks out mouse pointer while active
            window.input_mode_select.setCurrentIndex(0)  # Hybrid
            window.gesture.active = True
            window.drawing.handle(PenEvent("begin", 10, (100.0, 100.0), 0.18), 0.30)
            before_count = len(window.drawing.strokes)
            send_mouse(QMouseEvent.Type.MouseButtonPress, 800.0, 300.0)
            self.assertFalse(window._pointer_active)
            send_mouse(QMouseEvent.Type.MouseButtonRelease, 800.0, 300.0)
            self.drawing_finished = window.drawing.finish()
            window.gesture.reset()

            # 6. Bug 5 UI consistency: tool labels & single-finger status hint
            window._select_tool("shape")
            self.assertEqual(window.tool.text(), "Şekil")
            window.toolbar.apply("dock:pointer", window.drawing)
            window._sync_controls_from_drawing()
            self.assertEqual(window.tool.text(), "İmleç")
            window.gesture_mode_select.setCurrentIndex(1)
            self.assertIn("işaret parmağını", window._gesture_hint())
        finally:
            window.close()
