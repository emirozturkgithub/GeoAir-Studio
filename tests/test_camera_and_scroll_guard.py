from contextlib import closing
from importlib.util import find_spec
import os
import sys
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from geoair.camera import Camera, CameraEngine, CameraFormat


def _fake_cv(open_outcomes):
    """Build a fake cv2 module whose VideoCapture outcomes follow open_outcomes[(index, backend)]."""
    calls = []

    class FakeCap:
        def __init__(self, opened: bool):
            self._opened = opened
            self.released = False
            self.reads = 0

        def isOpened(self):
            return self._opened

        def release(self):
            self.released = True

        def set(self, *_):
            return True

        def get(self, prop):
            return 30.0 if prop == 5 else 0.0

        def read(self):
            self.reads += 1
            return True, SimpleNamespace(ndim=3, shape=(480, 640, 3), size=640 * 480 * 3)

    def video_capture(index, backend_val):
        calls.append((index, backend_val))
        seq = open_outcomes.get(backend_val, [False])
        opened = seq.pop(0) if len(seq) > 1 else seq[0]
        return FakeCap(opened)

    cv = SimpleNamespace(
        CAP_DSHOW=101,
        CAP_MSMF=102,
        CAP_ANY=103,
        CAP_PROP_BUFFERSIZE=1,
        CAP_PROP_FRAME_WIDTH=3,
        CAP_PROP_FRAME_HEIGHT=4,
        CAP_PROP_FPS=5,
        CAP_PROP_FOURCC=6,
        VideoWriter_fourcc=lambda *a: 0,
        VideoCapture=video_capture,
    )
    return cv, calls


class CameraMsmfPriorityAndReportingTests(unittest.TestCase):
    def test_msmf_retries_once_after_busy_open_and_reports_msmf(self):
        # MSMF fails on 1st attempt (e.g. driver still releasing after list_cameras), succeeds on 2nd
        cv, calls = _fake_cv({102: [False, True], 101: [True]})
        stop = Event()
        formats = []
        engine = CameraEngine(
            Camera(0, "MSMF"),
            CameraFormat((640, 480), 30.0),
            msmf_retry_delay=0.01,
        )
        with patch.object(sys, "platform", "win32"), patch.dict(sys.modules, {"cv2": cv}):
            with closing(engine.capture(stop, formats.append)) as gen:
                next(gen)
                stop.set()

        self.assertEqual(calls, [(0, 102), (0, 102)])
        self.assertEqual(engine.actual_backend, "MSMF")
        self.assertEqual(len(formats), 1)
        self.assertEqual(formats[0], CameraFormat((640, 480), 30.0))
        self.assertEqual(formats[0].backend, "MSMF")

    def test_msmf_falls_back_to_dshow_only_after_retry_and_reports_actual_backend(self):
        # MSMF fails both attempts -> falls back to DSHOW and reports actual_backend="DSHOW"
        cv, calls = _fake_cv({102: [False, False], 101: [True]})
        stop = Event()
        formats = []
        engine = CameraEngine(
            Camera(0, "MSMF"),
            CameraFormat((640, 480), 30.0),
            msmf_retry_delay=0.01,
        )
        with patch.object(sys, "platform", "win32"), patch.dict(sys.modules, {"cv2": cv}):
            with closing(engine.capture(stop, formats.append)) as gen:
                next(gen)
                stop.set()

        self.assertEqual(calls, [(0, 102), (0, 102), (0, 101)])
        self.assertEqual(engine.actual_backend, "DSHOW")
        self.assertEqual(len(formats), 1)
        self.assertEqual(formats[0].backend, "DSHOW")


@unittest.skipUnless(find_spec("PySide6"), "PySide6-Essentials kurulu değil.")
class ScrollWheelGuardAndCameraUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_settings_drawer_ignores_wheel_when_unfocused_and_allows_when_focused(self):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QSlider, QSpinBox
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.show()
            window.settings_toggle.setChecked(True)
            self.app.processEvents()

            # Every interactive control in settings_drawer must use StrongFocus
            for cls in (QComboBox, QSlider, QSpinBox, QDoubleSpinBox):
                for widget in window.settings_drawer.findChildren(cls):
                    self.assertEqual(widget.focusPolicy(), Qt.FocusPolicy.StrongFocus)

            def send_wheel(widget, delta_y: int = 120):
                ev = QWheelEvent(
                    QPointF(10.0, 10.0),
                    QPointF(10.0, 10.0),
                    QPointF(0.0, 0.0).toPoint(),
                    QPointF(0.0, float(delta_y)).toPoint(),
                    Qt.MouseButton.NoButton,
                    Qt.KeyboardModifier.NoModifier,
                    Qt.ScrollPhase.NoScrollPhase,
                    False,
                )
                self.app.sendEvent(widget, ev)
                return ev

            # Unfocused controls must ignore wheel events and keep their values unchanged
            window.clearFocus()
            self.app.processEvents()

            orig_slider = window.smooth_slider.value()
            ev_slider = send_wheel(window.smooth_slider, 120)
            self.assertEqual(window.smooth_slider.value(), orig_slider)
            self.assertFalse(ev_slider.isAccepted())

            orig_spin = window.pinch_start_spin.value()
            ev_spin = send_wheel(window.pinch_start_spin, 120)
            self.assertAlmostEqual(window.pinch_start_spin.value(), orig_spin, places=4)
            self.assertFalse(ev_spin.isAccepted())

            orig_combo = window.profile_select.currentIndex()
            ev_combo = send_wheel(window.profile_select, 120)
            self.assertEqual(window.profile_select.currentIndex(), orig_combo)
            self.assertFalse(ev_combo.isAccepted())

            # When explicitly focused, wheel event is NOT blocked by the guard
            window.pinch_start_spin.setFocus()
            self.app.processEvents()
            if window.pinch_start_spin.hasFocus():
                ev_focused = send_wheel(window.pinch_start_spin, 120)
                self.assertTrue(ev_focused.isAccepted())
        finally:
            window.close()

    def test_finish_scan_prefers_msmf_default_and_tick_reports_fallback_backend(self):
        from geoair.mailbox import Observations
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            # Even if DSHOW appears first in scan results, default selection picks MSMF
            window.scan_results.put(([Camera(0, "DSHOW"), Camera(0, "MSMF")], None))
            window._finish_scan()
            selected = window.camera_select.currentData()
            self.assertIsNotNone(selected)
            self.assertEqual(selected.backend, "MSMF")

            # If user manually saved DSHOW, respect saved preference
            window._saved_camera_index = 0
            window._saved_camera_backend = "DSHOW"
            window.camera_select.clear()
            window.scan_results.put(([Camera(0, "DSHOW"), Camera(0, "MSMF")], None))
            window._finish_scan()
            self.assertEqual(window.camera_select.currentData().backend, "DSHOW")

            # Transparent status bar & telemetry reporting on silent DSHOW fallback
            fake_session = SimpleNamespace(
                alive=True,
                camera=SimpleNamespace(
                    device=Camera(0, "MSMF"),
                    requested=CameraFormat((1280, 720), 30.0),
                    actual_backend="DSHOW",
                ),
                frames=SimpleNamespace(overwritten=0, peek=lambda: None),
                output=Observations(),
                status=lambda: (CameraFormat((1280, 720), 30.0, backend="DSHOW"), None),
                tracked_frame=lambda *_: None,
            )
            window.session = fake_session
            window._tick()
            self.assertIn("Arka uç: DSHOW (MSMF yerine)", window.statusBar().currentMessage())
            window._metrics_tick(initial=True)
            self.assertIn("Arka uç DSHOW", window.readout.text())
        finally:
            window.session = None
            window.close()
