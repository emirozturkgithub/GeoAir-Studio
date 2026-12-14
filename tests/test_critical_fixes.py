from importlib.util import find_spec
import os
from pathlib import Path
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import patch

import numpy as np
import sympy as sp

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from geoair.autosave import AUTOSAVE_FILENAME, has_recoverable_autosave
from geoair.config import BOARD_SIZE
from geoair.drawing import StrokeEngine
from geoair.gestures import PenEvent
from geoair.math_engine import (
    EquationParseError,
    MathCoordinateSystem,
    ParsedEquation,
    parse_equation,
    parse_parametric_equation,
    sample_equation,
)
from geoair.pages import BoardPage, render_page_thumbnail
from geoair.pipeline import CameraPipeline
from geoair.tracking import HandTrackingEngine, VideoTimestamps


class CriticalMathAndTrackingTests(unittest.TestCase):
    def test_parser_rejects_infinities_booleans_long_inputs_and_huge_exponents(self):
        bad_expressions = (
            "1/0",
            "log(0)",
            "tan(pi/2)",
            "cot(0)",
            "1/0 + x",
            "x < 2",
            "10^500000",
            "9^9^9",
            "2^2000",
            "x + " + "1+" * 110 + "1",
        )
        t0 = time.perf_counter()
        for raw in bad_expressions:
            with self.assertRaises(EquationParseError, msg=f"Reddedilmeliydi: {raw!r}"):
                parse_equation(raw)
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 2.5, f"Ayrıştırma beklenenden uzun sürdü: {elapsed:.2f}s")

        with self.assertRaises(EquationParseError):
            parse_parametric_equation("1/a + x", {"a": 0.0})

    def test_sampler_handles_extreme_or_complex_infinity_expr_safely(self):
        coords = MathCoordinateSystem(BOARD_SIZE, (-10.0, 10.0))
        x_sym = sp.Symbol("x", real=True)
        for expr in (sp.zoo, sp.oo, sp.Integer(2) ** 2000):
            parsed = ParsedEquation(raw="bad", normalized="bad", expr=expr, variable=x_sym)
            self.assertEqual(sample_equation(parsed, coords), [])

    def test_pipeline_set_dominant_hand_runs_on_tracking_thread(self):
        applied: list[tuple[str, str, bool]] = []
        frame_ready = threading.Event()
        dom_sent = threading.Event()
        second_seen = threading.Event()

        class FakeCamera:
            def run(self, stop, frames, on_format, on_capture):
                on_format((320, 240, 30.0))
                pixels = np.zeros((240, 320, 3), dtype=np.uint8)
                frames.publish(1_000_000, pixels)
                if not dom_sent.wait(2.0):
                    return
                frames.publish(20_000_000, pixels)
                second_seen.wait(2.0)

        class FakeTracker:
            def __init__(self, _model_path):
                self._count = 0

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def set_dominant_hand(self, dominant_hand, mirror_handedness=None):
                applied.append(
                    (threading.current_thread().name, dominant_hand, bool(mirror_handedness))
                )
                if dominant_hand == "left":
                    second_seen.set()

            def detect(self, pixels, time_ns, tracking_width):
                from geoair.observations import HandObservation

                self._count += 1
                if self._count == 1:
                    frame_ready.set()
                return HandObservation(time_ns, (pixels.shape[1], pixels.shape[0]), ()), 0.1

        from geoair.telemetry import Telemetry

        pipe = CameraPipeline(
            FakeCamera(),
            320,
            Path("unused.task"),
            Telemetry(),
            tracker_factory=FakeTracker,
            dominant_hand="auto",
            mirror_handedness=False,
        )
        pipe.start()
        try:
            self.assertTrue(frame_ready.wait(2.0))
            before = len(applied)
            pipe.set_dominant_hand("left", mirror_handedness=True)
            # Caller thread must never invoke tracker.set_dominant_hand synchronously
            self.assertEqual(len(applied), before)
            dom_sent.set()
            self.assertTrue(second_seen.wait(2.0))
            self.assertEqual(applied[-1], ("GeoAir-Tracking", "left", True))
        finally:
            pipe.shutdown()
            pipe.join(2.0)

    def test_hand_tracking_detect_snapshots_roi_against_concurrent_clear(self):
        import cv2

        engine = object.__new__(HandTrackingEngine)
        engine.cv = cv2
        engine.timestamps = VideoTimestamps()
        engine.dominant_hand = "auto"
        engine.mirror_handedness = False
        engine.num_hands = 1
        engine.enable_dynamic_roi = True
        engine.enable_low_light = False
        engine._clahe = None
        engine._gamma_lut = None
        engine._roi = (10, 10, 90, 90)
        engine._roi_streak = 0
        engine._prev_primary_center = None
        engine._prev_primary_handedness = ""
        engine._miss_frames = 0
        engine.last_roi = None
        engine.last_low_light_enhanced = False

        class FakeImage:
            def __init__(self, image_format=None, data=None):
                self.data = data

        engine.mp = types.SimpleNamespace(
            Image=FakeImage,
            ImageFormat=types.SimpleNamespace(SRGB=1),
        )

        class FakeLandmarker:
            def detect_for_video(_self, _image, _timestamp):
                # Simulate concurrent ROI reset mid-detect
                engine._roi = None
                pts = [
                    types.SimpleNamespace(x=0.5, y=0.5, z=0.0)
                    for _ in range(21)
                ]
                handedness = [types.SimpleNamespace(category_name="Right", score=0.95)]
                return types.SimpleNamespace(
                    hand_landmarks=[pts],
                    handedness=[handedness],
                    hand_world_landmarks=[],
                )

        engine.landmarker = FakeLandmarker()
        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        obs, _ = engine.detect(frame, 10_000_000, 160)
        self.assertEqual(engine.last_roi, (10, 10, 90, 90))
        self.assertTrue(obs.detected)
        # (0.5, 0.5) inside ROI (10..90, 10..90) maps back to (0.5, 0.5) in full 100x100 frame
        self.assertAlmostEqual(obs.landmarks[0][0], 0.5, places=4)
        self.assertAlmostEqual(obs.landmarks[0][1], 0.5, places=4)


@unittest.skipUnless(find_spec("PySide6") is not None, "PySide6-Essentials kurulu değil.")
class CriticalQtRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_autosave_recovery_roundtrip_and_preserves_on_error(self):
        from PySide6.QtWidgets import QMessageBox
        from geoair.ui import MainWindow

        with tempfile.TemporaryDirectory() as td:
            settings_file = Path(td) / "geoair_settings.json"
            autosave_file = Path(td) / AUTOSAVE_FILENAME

            w1 = MainWindow(auto_scan=False, settings_path=settings_file)
            try:
                w1._apply_preset_child()
                w1.drawing.handle(PenEvent("begin", 10, (100.0, 100.0), None), 0.30)
                w1.drawing.handle(PenEvent("point", 20, (220.0, 160.0), None), 0.30)
                w1.drawing.finish()
                saved_uid = w1.drawing.strokes[-1].uid
                w1._run_autosave()
                self.assertTrue(has_recoverable_autosave(autosave_file))
                saved_bytes = autosave_file.read_bytes()
            finally:
                w1.close()

            # Restore simulated crash recovery file for next launch
            autosave_file.write_bytes(saved_bytes)
            w2 = MainWindow(auto_scan=False, settings_path=settings_file)
            try:
                with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
                    w2._check_autosave_recovery()
                self.assertEqual(w2._workspace_mode, "free")
                self.assertTrue(w2.header_free_btn.isChecked())
                self.assertFalse(w2.header_work_btn.isChecked())
                self.assertEqual(len(w2.drawing.strokes), 1)
                self.assertGreater(w2.drawing.next_uid, saved_uid)
                self.assertFalse(has_recoverable_autosave(autosave_file))

                # Recovery file must NOT be deleted if load_project fails during recovery
                autosave_file.write_bytes(saved_bytes)
                self.assertTrue(has_recoverable_autosave(autosave_file))
                with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes), patch(
                    "geoair.ui.load_project", side_effect=OSError("disk error")
                ):
                    w2._check_autosave_recovery()
                self.assertTrue(autosave_file.exists())

                # Declining recovery deletes the file
                with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
                    w2._check_autosave_recovery()
                self.assertFalse(autosave_file.exists())
            finally:
                w2.close()

    def test_render_page_thumbnail_renders_all_stroke_types(self):
        from PySide6.QtGui import QColor

        engine = StrokeEngine()
        engine.color = "#dc2626"
        engine.width = 5
        engine.handle(PenEvent("begin", 10, (120.0, 120.0), None), 0.30)
        engine.handle(PenEvent("point", 20, (320.0, 220.0), None), 0.30)
        engine.finish()

        engine.tool = "shape"
        engine.shape = "line"
        engine.handle(PenEvent("begin", 30, (420.0, 140.0), None), 0.30)
        engine.handle(PenEvent("point", 40, (660.0, 260.0), None), 0.30)
        engine.finish()

        engine.add_text_stroke("Test Notu", (200.0, 400.0), color="#1d4ed8", font_size=24)
        engine.add_graph_strokes(
            [[(100.0, 500.0), (500.0, 500.0)]],
            label="f(x) = 1",
            label_point=(520.0, 500.0),
            color="#16a34a",
            key_points=[((300.0, 500.0), "K", "root")],
        )
        page = BoardPage(strokes=list(engine.strokes), guide="axes")

        for light in (True, False):
            pm = render_page_thumbnail(page, light_theme=light)
            self.assertFalse(pm.isNull())
            img = pm.toImage()
            bg = QColor("#FFFFFF") if light else QColor("#181A20")
            has_ink = any(
                img.pixelColor(x, y) != bg
                for x in range(0, img.width(), 4)
                for y in range(0, img.height(), 4)
            )
            self.assertTrue(has_ink)

    def test_spotlight_renders_with_tuple_cursor(self):
        from geoair.board import Board
        from geoair.telemetry import Telemetry

        drawing = StrokeEngine()
        board = Board(drawing, Telemetry())
        board.resize(640, 360)
        board.set_focus_overlay_mode("spotlight")
        board.cursor = (420.0, 260.0)
        pm = board.grab()
        self.assertFalse(pm.isNull())

    def test_open_guide_popover_selection_does_not_crash(self):
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            self.app.processEvents()
            window._open_dock_popover("guide")
            self.assertTrue(window._popovers["guide"].isVisible())
            window._pop_guide_buttons["unit_circle"].click()
            self.assertEqual(window.board.guide, "unit_circle")
            self.assertTrue(window._pop_uc_angles_check.isVisible())
            window._pop_guide_buttons["axes"].click()
            self.assertEqual(window.board.guide, "axes")
        finally:
            window.close()

    def test_equation_panel_debounce_and_plot_error_handling(self):
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.equation_panel.input_edit.setText("x^2 + 1")
            self.assertIn("x² + 1", window.equation_panel.preview_label.text())
            deadline = time.perf_counter() + 1.0
            while window.equation_panel.valid_badge.text() != "✓ Hazır" and time.perf_counter() < deadline:
                self.app.processEvents()
                time.sleep(0.01)
            self.assertEqual(window.equation_panel.valid_badge.text(), "✓ Hazır")

            with patch("geoair.ui.sample_equation", side_effect=RuntimeError("boom")):
                window._plot_equation("x^2")
                self.assertIn("Grafik hesaplanamadı", window.equation_panel.status_label.text())

                entry_id = window.equation_panel.add_plotted_entry(
                    "g(x)", "g(x) = a*x", "a*x", "#2563EB", [], params={"a": 1.0}
                )
                window._update_parametric_equation(entry_id, {"a": 2.0})
                self.assertIn("Grafik güncellenemedi", window.equation_panel.status_label.text())
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
