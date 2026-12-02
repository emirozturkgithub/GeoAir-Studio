from importlib.util import find_spec
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from geoair.config import MODEL_PATH
from geoair.drawing import StrokeEngine
from geoair.gestures import PenEvent


def point(drawing, kind, x, time_ns):
    drawing.handle(PenEvent(kind, time_ns, (x, 100.0), 0.16), 0.28)


@unittest.skipUnless(find_spec("PySide6"), "PySide6-Essentials kurulu değil.")
class QtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_raster_rebuild_after_erase_undo_clear_and_resize(self):
        from geoair.raster import RasterCache

        engine, cache = StrokeEngine(), RasterCache()
        point(engine, "begin", 99.0, 0)
        point(engine, "point", 130.0, 70_000_000)
        engine.finish()
        cache.update(engine)
        self.assertGreater(cache.static.pixelColor(113, 100).alpha(), 0)
        engine.clear()
        cache.update(engine)
        self.assertEqual(cache.static.pixelColor(113, 100).alpha(), 0)
        engine.undo()
        cache.resize((640, 360))
        cache.update(engine)
        self.assertGreater(cache.static.pixelColor(56, 50).alpha(), 0)
        engine.eraser = True
        point(engine, "begin", 101.0, 90_000_000)
        engine.finish()
        cache.update(engine)
        self.assertEqual(cache.static.pixelColor(56, 50).alpha(), 0)

    def test_active_cache_adds_new_segments(self):
        from geoair.raster import RasterCache

        drawing, cache = StrokeEngine(), RasterCache()
        point(drawing, "begin", 70.0, 0)
        point(drawing, "point", 90.0, 60_000_000)
        cache.update(drawing)
        self.assertEqual(cache.active_count, 1)
        point(drawing, "point", 120.0, 130_000_000)
        cache.update(drawing)
        self.assertEqual(cache.active_count, 2)
        self.assertGreater(cache.active.pixelColor(80, 100).alpha(), 0)
        self.assertEqual(cache.active.pixelColor(110, 100).alpha(), 0)
        drawing.finish()
        cache.update(drawing)
        self.assertEqual(cache.active_count, 0)
        self.assertEqual(cache.active.pixelColor(80, 100).alpha(), 0)
        self.assertGreater(cache.static.pixelColor(110, 100).alpha(), 0)

    def test_profile_change_keeps_stroke_and_close_releases_camera(self):
        from geoair.camera import Camera
        from geoair.ui import MainWindow

        class FakePipeline:
            def __init__(self, camera, *_):
                self.camera = camera
                self.alive = False

            def start(self):
                self.alive = True

            def status(self):
                return None, None

            def shutdown(self):
                self.alive = False

            def join(self, _):
                return True

        with TemporaryDirectory() as directory:
            model = Path(directory) / "hand_landmarker.task"
            model.touch()
            window = MainWindow(pipeline_factory=FakePipeline, model_path=model, auto_scan=False)
            window.camera_select.addItem("Test", Camera(0, "DSHOW"))
            point(window.drawing, "begin", 99.0, 0)
            window.drawing.finish()
            try:
                window.show()
                self.app.processEvents()
                window._start_camera()
                old = window.session
                window.profile_select.setCurrentText("Balanced")
                self.assertFalse(old.alive)
                window._tick()
                self.assertEqual(window.session.camera.requested.size, (1280, 720))
                self.assertEqual(len(window.drawing.strokes), 1)
                self.assertIsInstance(window.width(), int)
                window.close()
                self.assertTrue(window.closing)
                window._tick()
                self.assertIsNone(window.session)
                self.assertFalse(window.display_timer.isActive())
            finally:
                window.close()

    def test_toolbar_and_shapes_render_on_board(self):
        from geoair.board import Board
        from geoair.telemetry import Telemetry
        from geoair.toolbar import AirToolbar

        drawing, telemetry, toolbar = StrokeEngine(), Telemetry(), AirToolbar()
        board = Board(drawing, telemetry, toolbar)
        board.resize(640, 360)
        toolbar.apply("dock:pen", drawing)
        toolbar.apply("pen_type:highlighter", drawing)
        toolbar.apply("color:rainbow", drawing)
        point(drawing, "begin", 150.0, 0)
        point(drawing, "point", 300.0, 40_000_000)
        drawing.finish()
        toolbar.apply("shape:arrow", drawing)
        drawing.handle(PenEvent("begin", 50_000_000, (400.0, 200.0), 0.16), 0.28)
        drawing.handle(PenEvent("point", 70_000_000, (550.0, 300.0), 0.16), 0.28)
        drawing.finish()
        board.grab()
        self.assertEqual(len(drawing.strokes), 2)
        board.close()


@unittest.skipUnless(find_spec("mediapipe") and find_spec("cv2") and MODEL_PATH.is_file(),
                     "OpenCV, MediaPipe veya yerel model eksik.")
class ModelTests(unittest.TestCase):
    def test_offline_cpu_execution_of_model(self):
        import numpy as np
        from geoair.tracking import HandTrackingEngine

        black = np.zeros((480, 640, 3), dtype=np.uint8)
        with HandTrackingEngine() as tracker:
            for time_ns in (0, 2, 60_000_000):
                observation, milliseconds = tracker.detect(black, time_ns, 320)
                self.assertFalse(observation.detected)
                self.assertEqual(observation.frame_size, (640, 480))
                self.assertGreater(milliseconds, 0)
