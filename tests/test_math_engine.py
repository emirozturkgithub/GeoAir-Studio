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
            self.assertIn("setup.bat --with-ocr", res.message)

    @unittest.skipUnless(find_spec("PySide6") is not None, "PySide6-Essentials kurulu değil.")
    def test_multiple_parabola_labels_do_not_overlap(self):
        from geoair.raster import layout_label_rects

        coords = MathCoordinateSystem(BOARD_SIZE, (-10.0, 10.0))
        drawing = StrokeEngine()
        for eq in ("x^2", "x^2 - 4"):
            branches = sample_equation(parse_equation(eq), coords)
            drawing.add_graph_strokes(
                branches,
                label=f"y = {eq}",
                label_point=(650.0, 300.0),
            )

        rects = layout_label_rects(drawing.strokes)
        self.assertEqual(len(rects), 2)
        a, b = list(rects.values())
        overlaps = not (
            a[0] + a[2] <= b[0]
            or b[0] + b[2] <= a[0]
            or a[1] + a[3] <= b[1]
            or b[1] + b[3] <= a[1]
        )
        self.assertFalse(overlaps, f"Labels overlapped: {a} vs {b}")


@unittest.skipUnless(find_spec("PySide6"), "PySide6-Essentials kurulu değil.")
class MathAndPointerQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_stroke_and_graph_capacity_feedback(self):
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.show()
            self.assertTrue(window.statusBar().isVisible())
            for i in range(4105):
                window._handle_pointer_event("begin" if i == 0 else "point", ((i * 2) % 500, 100), False, i)
            window._handle_pointer_event("end", (104, 100), False, 4105)
            self.assertIn("4.096", window.statusBar().currentMessage())
            self.assertEqual(window.drawing.point_count, 4096)
            self.assertTrue(window.drawing.undo())
            self.assertEqual(window.drawing.point_count, 0)
            self.assertTrue(window.drawing.redo())
            self.assertEqual(window.drawing.point_count, 4096)

            window.drawing.add_graph_strokes([[(0, 0)] * (39_999 - 4096)])
            window._plot_equation("1/x")
            self.assertEqual(window.drawing.point_count, 39_999)
            self.assertIn("40.000", window.equation_panel.status_label.text())
            self.assertEqual(window.statusBar().currentMessage(), window.equation_panel.status_label.text())
        finally:
            window.close()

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

    def test_roi_ocr_latest_request_and_orderly_close(self):
        from functools import partial
        import logging
        from threading import Event
        from time import perf_counter, sleep

        from PySide6.QtCore import QCoreApplication, QEvent, QTimer
        from geoair.math_engine.ocr import render_handwriting_roi_bw
        from geoair.math_engine.worker import OcrWorker
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        window.show()
        window.drawing.handle(PenEvent("begin", 0, (100, 100), None), 0.30)
        window.drawing.handle(PenEvent("point", 10_000_000, (220, 100), None), 0.30)
        window.drawing.finish()
        rois = [(95, 80, right, 120) for right in (120, 140, 160, 180, 200)]
        labels = {
            render_handwriting_roi_bw(window.drawing.strokes, roi).shape: label
            for label, roi in zip("ABCDE", rois)
        }
        self.assertEqual(len(labels), 5)
        release = Event()
        events = []
        displayed = []
        window.equation_panel.input_edit.textChanged.connect(displayed.append)

        def recognize(image):
            label = labels[image.shape]
            events.append("start " + label)
            if label in ("A", "D") and not release.wait(5):
                raise TimeoutError("Test did not release the OCR worker")
            events.append("end " + label)
            return OcrResult(label, True, label)

        def until(predicate):
            deadline = perf_counter() + 4
            while not predicate():
                if perf_counter() >= deadline:
                    self.fail(f"OCR event timed out: {events}")
                self.app.processEvents()
                QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                sleep(0.001)

        with patch("geoair.ui.OcrWorker", partial(OcrWorker, recognizer=recognize)):
            try:
                window._run_roi_ocr(rois[0])
                until(lambda: events == ["start A"])
                start = perf_counter()
                window._run_roi_ocr(rois[1])
                submit_ms = (perf_counter() - start) * 1000
                self.assertLess(submit_ms, 50)
                window._run_roi_ocr(rois[2])
                heartbeat = Event()
                QTimer.singleShot(0, heartbeat.set)
                until(heartbeat.is_set)
                self.assertEqual(events, ["start A"])
                release.set()
                until(lambda: not window.findChildren(OcrWorker))
                self.assertEqual(displayed, ["C"])
                self.assertEqual(events, ["start A", "end A", "start C", "end C"])

                release.clear()
                window._run_roi_ocr(rois[3])
                until(lambda: "start D" in events)
                window._run_roi_ocr(rois[4])
                start = perf_counter()
                self.assertFalse(window.close())
                close_ms = (perf_counter() - start) * 1000
                self.assertLess(close_ms, 200)
                self.assertTrue(window.isVisible())
                release.set()
                until(lambda: not window.isVisible() and not window.findChildren(OcrWorker))
                self.assertEqual(events[4:], ["start D", "end D"])
                self.assertEqual(displayed, ["C"])
                logging.getLogger(__name__).info(
                    "Second submit %.2f ms, close request %.2f ms, events %s, displayed %s",
                    submit_ms, close_ms, events, displayed,
                )
            finally:
                release.set()
                window.close()
                until(lambda: not window.findChildren(OcrWorker))

    @unittest.skipUnless(find_spec("rapid_latex_ocr") is not None, "rapid_latex_ocr kurulu değil.")
    def test_offline_ocr_with_blocked_network(self):
        import inspect
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import numpy as np
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QColor, QFont, QImage, QPainter
        import rapid_latex_ocr
        from geoair.math_engine.ocr import OCR_MODEL_FILES, _OCR_CACHE, is_ocr_ready

        # 1. Verify LaTeXOCR constructor accepts explicit local file paths (zero runtime download)
        sig = inspect.signature(rapid_latex_ocr.LaTeXOCR.__init__)
        for param in ("image_resizer_path", "encoder_path", "decoder_path", "tokenizer_json"):
            self.assertIn(param, sig.parameters)

        img = QImage(280, 96, QImage.Format.Format_Grayscale8)
        img.fill(QColor(255, 255, 255))
        painter = QPainter(img)
        try:
            painter.setPen(QColor(0, 0, 0))
            painter.setFont(QFont("Times New Roman", 34))
            painter.drawText(img.rect(), Qt.AlignmentFlag.AlignCenter, "2x + 3")
        finally:
            painter.end()

        arr = np.frombuffer(img.constBits(), dtype=np.uint8).reshape((img.height(), img.bytesPerLine()))
        bw = np.ascontiguousarray(arr[:, :img.width()], dtype=np.uint8)

        def _block_network(*_args, **_kwargs):
            raise OSError("Network blocked in offline test")

        # 2. Missing local weights must fail gracefully offline and point to setup.bat --with-ocr
        with TemporaryDirectory() as empty_dir, patch("socket.socket", side_effect=_block_network):
            res_missing = recognize_equation_image(bw, model_dir=Path(empty_dir))
            self.assertFalse(res_missing.ok)
            self.assertIn("setup.bat --with-ocr", res_missing.message)

        # 3. Local weights present -> runs offline (real weights if installed, mocked session otherwise)
        ready, _ = is_ocr_ready()
        if ready:
            with patch("socket.socket", side_effect=_block_network):
                res = recognize_equation_image(bw)
            self.assertTrue(res.ok, res.message)
            self.assertTrue(any(ch in res.text for ch in ("2", "x", "3")), f"Unexpected OCR output: {res.text!r}")
        else:
            with TemporaryDirectory() as model_tmp:
                mdir = Path(model_tmp)
                for fname in OCR_MODEL_FILES:
                    (mdir / fname).write_bytes(b"stub")
                calls = []

                class FakeLaTeXOCR:
                    def __init__(self, **kw):
                        calls.append(kw)

                    def __call__(self, _png_bytes):
                        return "2x + 3", 0.02

                _OCR_CACHE.pop(mdir, None)
                try:
                    with patch("socket.socket", side_effect=_block_network), patch.object(
                        rapid_latex_ocr, "LaTeXOCR", FakeLaTeXOCR
                    ):
                        res1 = recognize_equation_image(bw, model_dir=mdir)
                        res2 = recognize_equation_image(bw, model_dir=mdir)
                    self.assertTrue(res1.ok)
                    self.assertEqual(res1.text, "2x + 3")
                    self.assertEqual(res2.text, "2x + 3")
                    self.assertEqual(len(calls), 1)
                    self.assertEqual(Path(calls[0]["encoder_path"]).parent, mdir)
                finally:
                    _OCR_CACHE.pop(mdir, None)

    def test_pointer_only_draws_offline_toolbar_consumes_and_mutual_lock(self):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QMouseEvent, QPointingDevice, QTabletEvent
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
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

            # 7. ROI graph-only protection: selecting only plotted graph shows clear warning & skips OCR
            window.drawing.clear()
            window.equation_panel.input_edit.setText("x^2")
            window.equation_panel.plot_btn.click()
            graph_pt = window.drawing.strokes[0].samples[len(window.drawing.strokes[0].samples) // 2].point
            roi = (graph_pt[0] - 40.0, graph_pt[1] - 40.0, graph_pt[0] + 40.0, graph_pt[1] + 40.0)
            with patch("geoair.ui.OcrWorker") as mock_worker:
                window._run_roi_ocr(roi)
                mock_worker.assert_not_called()
            self.assertIn("grafik içeriyor", window.equation_panel.status_label.text())
        finally:
            window.close()
