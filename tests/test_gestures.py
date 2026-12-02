from importlib.util import find_spec
from math import cos, radians, sin
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from geoair.config import BOARD_SIZE
from geoair.drawing import StrokeEngine
from geoair.geometry import finger_posture, pinch_ratio
from geoair.gestures import GestureEngine, PenEvent
from geoair.observations import HandObservation
from geoair.tracking import HandTrackingEngine


def _pinch_obs(ms, ratio, x=0.5, y=0.4, z_diff=0.0, size=BOARD_SIZE):
    w, h = size
    pts = [(x, y)] * 21
    pts[0] = (x, y + 0.30)
    pts[9] = (x, y + 0.10)  # palm = 0.20
    pts[4] = (x + ratio * 0.20 * h / w, y)
    depths = [0.0] * 21
    depths[4] = z_diff
    return HandObservation(ms * 1_000_000, size, tuple(pts), tuple(depths))


def _pose_obs(
    ms,
    index_ext=True,
    middle_ext=False,
    ring_ext=False,
    pinky_ext=False,
    thumb_spread=0.45,
    thumb_ext=False,
    angle_deg=0.0,
    x=0.5,
    y=0.75,
    size=BOARD_SIZE,
):
    """Build a 21-point hand skeleton rotated by angle_deg in normalized screen space."""
    w, h = size
    aspect = w / h
    rad = radians(angle_deg)
    c, s = cos(rad), sin(rad)

    def to_norm(mx, my):
        rx = mx * c - my * s
        ry = mx * s + my * c
        return (x + rx / aspect, y + ry)

    pts = [to_norm(0.0, 0.0)] * 21
    palm = 0.20
    pts[0] = to_norm(0.0, 0.0)
    pts[9] = to_norm(0.0, -palm)

    # Index (5, 6, 8), Middle (9, 10, 12), Ring (13, 14, 16), Pinky (17, 18, 20)
    fingers = (
        (5, 6, 8, -0.05, index_ext),
        (9, 10, 12, 0.00, middle_ext),
        (13, 14, 16, 0.05, ring_ext),
        (17, 18, 20, 0.10, pinky_ext),
    )
    for mcp, pip, tip, bx, extended in fingers:
        pts[mcp] = to_norm(bx, -palm)
        pts[pip] = to_norm(bx, -palm - 0.09)
        tip_y = -palm - (0.18 if extended else 0.04)
        pts[tip] = to_norm(bx, tip_y)

    # Thumb (2, 3, 4) relative to index MCP (5) at (-0.05, -0.20)
    pts[2] = to_norm(-0.08, -0.10)
    pts[3] = to_norm(-0.11, -0.16)
    pts[4] = to_norm(-0.05 - thumb_spread * palm, -0.20 - (0.06 if thumb_ext else 0.0))
    return HandObservation(ms * 1_000_000, size, tuple(pts))


class FastReleaseAndDepthTests(unittest.TestCase):
    def test_fast_release_on_threshold_and_opening_velocity(self):
        # 1. Instant cut when ratio reaches end threshold
        engine = GestureEngine()
        for ms, ratio in ((0, 0.7), (10, 0.18), (38, 0.18)):
            engine.update(_pinch_obs(ms, ratio))
        self.assertTrue(engine.active)

        end_ev = engine.update(_pinch_obs(54, 0.44))
        self.assertEqual([e.kind for e in end_ev], ["end"])
        self.assertTrue(end_ev[0].opening)
        self.assertFalse(engine.active)

        # 2. Instant cut on rapid opening velocity even slightly below end (e.g. 0.39)
        engine2 = GestureEngine()
        for ms, ratio in ((0, 0.7), (10, 0.18), (38, 0.18)):
            engine2.update(_pinch_obs(ms, ratio))
        self.assertTrue(engine2.active)
        fast_ev = engine2.update(_pinch_obs(54, 0.39))
        self.assertEqual([e.kind for e in fast_ev], ["end"])
        self.assertTrue(fast_ev[0].opening)
        self.assertFalse(engine2.active)

    def test_release_trims_fling_tail_in_40_to_60_ms_window(self):
        # Simulate sideways fling during release in last 50 ms
        drawing = StrokeEngine()
        drawing.handle(PenEvent("begin", 0, (100.0, 200.0), 0.18), 0.28)
        drawing.handle(PenEvent("point", 60_000_000, (140.0, 200.0), 0.18), 0.28)
        drawing.handle(PenEvent("point", 120_000_000, (180.0, 200.0), 0.18), 0.28)
        # Sideways fling point 25 ms before release while pinch is opening (0.35 > 0.28)
        drawing.handle(PenEvent("point", 145_000_000, (310.0, 260.0), 0.35), 0.28)
        drawing.handle(PenEvent("end", 170_000_000, ratio=0.45, opening=True), 0.28)
        pts = [s.point for s in drawing.strokes[0].samples]
        self.assertEqual(pts, [(100.0, 200.0), (140.0, 200.0), (180.0, 200.0)])

        # Also works in single-finger mode (ratio=None)
        drawing2 = StrokeEngine()
        drawing2.handle(PenEvent("begin", 0, (100.0, 200.0), None), 0.28)
        drawing2.handle(PenEvent("point", 50_000_000, (160.0, 200.0), None), 0.28)
        drawing2.handle(PenEvent("point", 100_000_000, (220.0, 200.0), None), 0.28)
        drawing2.handle(PenEvent("point", 150_000_000, (350.0, 290.0), None), 0.28)
        drawing2.handle(PenEvent("end", 175_000_000, ratio=None, opening=True), 0.28)
        pts2 = [s.point for s in drawing2.strokes[0].samples]
        self.assertEqual(pts2, [(100.0, 200.0), (160.0, 200.0), (220.0, 200.0)])

    def test_jump_guard_cuts_without_adding_jump_point(self):
        engine, strokes = GestureEngine(mirror=False), StrokeEngine()
        for ms, x, ratio in ((0, 0.20, 0.7), (10, 0.20, 0.16), (38, 0.22, 0.16), (54, 0.36, 0.16)):
            for ev in engine.update(_pinch_obs(ms, ratio, x=x)):
                strokes.handle(ev, engine.thresholds[0])
        # Fast deliberate stroke while tightly pinched stays active
        self.assertTrue(engine.active)

        # Sudden >12% board jump (>153.6px, here +0.25*1280=320px) + opening tendency (0.31 > 0.28)
        jump_events = engine.update(_pinch_obs(70, 0.31, x=0.61))
        for ev in jump_events:
            strokes.handle(ev, engine.thresholds[0])
        self.assertEqual([e.kind for e in jump_events], ["end"])
        self.assertFalse(engine.active)
        self.assertIsNone(strokes.active)
        self.assertTrue(all(s.point[0] < 550.0 for s in strokes.strokes[0].samples))

    def test_3d_depth_z_breaks_2d_overlapping_pinch_and_tracking_reads_z(self):
        # Thumb & index completely overlap in 2D (ratio=0.0), separated along z
        obs_3d = _pinch_obs(0, 0.0, z_diff=0.14)
        ratio_3d = pinch_ratio(obs_3d.landmarks, 16 / 9, obs_3d.depths)
        self.assertIsNotNone(ratio_3d)
        self.assertGreater(ratio_3d, 0.43)

        engine = GestureEngine()
        for ms, z in ((0, 0.14), (10, 0.0), (38, 0.0)):
            engine.update(_pinch_obs(ms, 0.0, z_diff=z))
        self.assertTrue(engine.active)
        end_ev = engine.update(_pinch_obs(54, 0.0, z_diff=0.14))
        self.assertEqual([e.kind for e in end_ev], ["end"])
        self.assertFalse(engine.active)

        # Verify HandTrackingEngine extracts depths tuple
        class FakeLandmarker:
            def detect_for_video(self, image, timestamp):
                pts = [SimpleNamespace(x=0.5, y=0.5, z=-0.02 * i) for i in range(21)]
                return SimpleNamespace(hand_landmarks=[pts])

            def close(self):
                pass

        fake_mp = SimpleNamespace(
            ImageFormat=SimpleNamespace(SRGB="SRGB"),
            Image=lambda image_format, data: (image_format, data),
            tasks=SimpleNamespace(
                BaseOptions=lambda **kw: kw,
                vision=SimpleNamespace(
                    RunningMode=SimpleNamespace(VIDEO="VIDEO"),
                    HandLandmarkerOptions=lambda **kw: kw,
                    HandLandmarker=SimpleNamespace(create_from_options=lambda opts: FakeLandmarker()),
                ),
            ),
        )
        fake_mp.tasks.BaseOptions.Delegate = SimpleNamespace(CPU="CPU")
        fake_cv = SimpleNamespace(
            INTER_AREA=1,
            COLOR_BGR2RGB=1,
            resize=lambda frame, size, interpolation: frame,
            cvtColor=lambda frame, code: frame,
        )
        with TemporaryDirectory() as directory:
            model = Path(directory) / "hand_landmarker.task"
            model.write_bytes(b"mock")
            with patch.dict(sys.modules, {"cv2": fake_cv, "mediapipe": fake_mp}):
                with HandTrackingEngine(model) as tracker:
                    obs, _ = tracker.detect(SimpleNamespace(ndim=3, shape=(240, 320, 3), size=1), 1000, 320)
        self.assertEqual(len(obs.depths), 21)
        self.assertAlmostEqual(obs.depths[4], -0.08)


class SingleFingerModeTests(unittest.TestCase):
    def test_rotation_invariant_single_index_and_instant_release(self):
        for angle in (0.0, 45.0, 90.0, -35.0):
            # Upright or tilted hand: only index open starts; natural thumb doesn't block
            open_hand = _pose_obs(0, index_ext=True, middle_ext=True, ring_ext=True, pinky_ext=True, angle_deg=angle)
            posture_open = finger_posture(open_hand.landmarks, 16 / 9)
            self.assertIsNotNone(posture_open)
            self.assertTrue(posture_open.release_now)

            index_only = _pose_obs(10, index_ext=True, thumb_spread=0.45, angle_deg=angle)
            posture_idx = finger_posture(index_only.landmarks, 16 / 9)
            self.assertTrue(posture_idx.only_index_start, f"failed start at angle {angle}")
            self.assertFalse(posture_idx.release_now)

            # Opening ANY other finger or closing index triggers instant release_now
            for kw in (
                {"middle_ext": True},
                {"ring_ext": True},
                {"pinky_ext": True},
                {"thumb_spread": 0.90, "thumb_ext": True},
                {"index_ext": False},
            ):
                obs = _pose_obs(20, angle_deg=angle, **kw)
                self.assertTrue(finger_posture(obs.landmarks, 16 / 9).release_now, f"failed release {kw} at {angle}")

    def test_single_finger_engine_lifecycle_and_jump_guard(self):
        engine = GestureEngine(mode="index", mirror=False)
        # Arm with multi-finger open hand
        self.assertEqual(engine.update(_pose_obs(0, index_ext=True, middle_ext=True)), ())
        # Confirm 24ms with only index extended
        self.assertEqual(engine.update(_pose_obs(10, index_ext=True)), ())
        ev = engine.update(_pose_obs(38, index_ext=True, x=0.52))
        self.assertEqual([e.kind for e in ev], ["begin", "point"])
        self.assertTrue(engine.active)

        # Natural slight thumb relaxation stays active
        pt_ev = engine.update(_pose_obs(54, index_ext=True, thumb_spread=0.50, x=0.53))
        self.assertEqual([e.kind for e in pt_ev], ["point"])
        self.assertTrue(engine.active)

        # Opening middle finger cuts IMMEDIATELY in 1 frame
        end_ev = engine.update(_pose_obs(70, index_ext=True, middle_ext=True, x=0.54))
        self.assertEqual([e.kind for e in end_ev], ["end"])
        self.assertTrue(end_ev[0].opening)
        self.assertFalse(engine.active)

        # Jump >12% with index starting to curl cuts without emitting point
        engine.update(_pose_obs(100, index_ext=True, x=0.20))
        engine.update(_pose_obs(130, index_ext=True, x=0.22))
        self.assertTrue(engine.active)
        jump_end = engine.update(_pose_obs(146, index_ext=False, x=0.45))
        self.assertEqual([e.kind for e in jump_end], ["end"])
        self.assertFalse(engine.active)


@unittest.skipUnless(find_spec("PySide6"), "PySide6-Essentials kurulu değil.")
class CursorAndGestureSelectorQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_cursor_renders_hollow_on_hover_and_filled_when_active(self):
        from PySide6.QtGui import QColor, QImage, QPainter
        from geoair.drawing import StrokeEngine
        from geoair.raster import draw_cursor

        drawing = StrokeEngine()
        drawing.color = "#ff0000"
        drawing.width = 6

        def render_center_color(active: bool) -> QColor:
            img = QImage(100, 100, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(QColor("#20262f"))
            painter = QPainter(img)
            try:
                draw_cursor(painter, (50.0, 50.0), drawing, active=active)
            finally:
                painter.end()
            return img.pixelColor(50, 50)

        hover_center = render_center_color(False)
        active_center = render_center_color(True)
        # Hover center matches background (#20262f); Active center is bright red (#ff0000)
        self.assertEqual(hover_center.name(), "#20262f")
        self.assertEqual(active_center.name(), "#ff0000")

    def test_ui_gesture_mode_selector_switches_engine_mode(self):
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False)
        try:
            self.assertEqual(window.gesture.mode, "pinch")
            window.gesture_mode_select.setCurrentIndex(1)
            self.assertEqual(window.gesture.mode, "index")
            window.gesture_mode_select.setCurrentIndex(0)
            self.assertEqual(window.gesture.mode, "pinch")
        finally:
            window.close()
