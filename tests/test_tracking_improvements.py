from importlib.util import find_spec
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np

from geoair.config import BOARD_SIZE
from geoair.filtering import OneEuroFilter
from geoair.geometry import pinch_ratio
from geoair.gestures import GestureEngine, REAPPEAR_RESET_LIMIT
from geoair.observations import HandObservation
from geoair.tracking import (
    HandTrackingEngine,
    compute_roi_box,
    enhance_low_light_rgb,
    remap_roi_landmarks,
)


def _make_hand_pts(cx: float, cy: float, spread: float = 0.04, z: float = -0.02):
    pts = [SimpleNamespace(x=cx, y=cy, z=z) for _ in range(21)]
    pts[0] = SimpleNamespace(x=cx, y=cy + 0.08, z=z)
    pts[9] = SimpleNamespace(x=cx, y=cy, z=z)
    pts[5] = SimpleNamespace(x=cx - spread, y=cy, z=z)
    pts[17] = SimpleNamespace(x=cx + spread, y=cy, z=z)
    pts[8] = SimpleNamespace(x=cx - 0.01, y=cy - 0.06, z=z)
    pts[4] = SimpleNamespace(x=cx - 0.02, y=cy - 0.05, z=z)
    return pts


def _make_world_pts(tip_gap_m: float, palm_m: float = 0.09, z_gap_m: float = 0.0):
    pts = [(0.0, 0.0, 0.0)] * 21
    pts[0] = (0.0, palm_m, 0.0)
    pts[9] = (0.0, 0.0, 0.0)
    pts[5] = (-0.03, 0.0, 0.0)
    pts[17] = (0.03, 0.0, 0.0)
    pts[6] = (-0.03, -0.03, 0.0)
    pts[7] = (-0.03, -0.05, 0.0)
    pts[8] = (-0.03, -0.07, 0.0)
    pts[4] = (-0.03 + tip_gap_m, -0.07, z_gap_m)
    return tuple(pts)


def _fake_mediapipe(detect_fn):
    class FakeLandmarker:
        def detect_for_video(self, image, timestamp):
            return detect_fn(image, timestamp)

        def close(self):
            pass

    fake_mp = SimpleNamespace(
        ImageFormat=SimpleNamespace(SRGB="SRGB"),
        Image=lambda image_format, data: SimpleNamespace(image_format=image_format, data=data),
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
    return fake_mp


def _pinch_obs_2d_3d(ms, ratio_2d, x=0.5, y=0.4, world_landmarks=()):
    w, h = BOARD_SIZE
    pts = [(x, y)] * 21
    pts[0] = (x, y + 0.30)
    pts[9] = (x, y + 0.10)  # palm = 0.20
    pts[4] = (x + ratio_2d * 0.20 * h / w, y)
    return HandObservation(
        ms * 1_000_000,
        BOARD_SIZE,
        tuple(pts),
        world_landmarks=world_landmarks,
    )


class DominantHandAndWorldLandmarkTests(unittest.TestCase):
    def test_nearest_hand_prevents_jump_when_second_hand_enters_at_index_zero(self):
        import cv2

        hand_a = _make_hand_pts(0.25, 0.50)
        hand_b = _make_hand_pts(0.78, 0.52)
        frames_results = [
            SimpleNamespace(
                hand_landmarks=[hand_a],
                handedness=[[SimpleNamespace(category_name="Right", score=0.96)]],
            ),
            # Second hand enters and MediaPipe places it at index 0!
            SimpleNamespace(
                hand_landmarks=[hand_b, _make_hand_pts(0.27, 0.51)],
                handedness=[
                    [SimpleNamespace(category_name="Left", score=0.94)],
                    [SimpleNamespace(category_name="Right", score=0.95)],
                ],
            ),
        ]
        call_idx = {"i": 0}

        def detect_fn(image, ts):
            res = frames_results[call_idx["i"]]
            call_idx["i"] += 1
            return res

        fake_mp = _fake_mediapipe(detect_fn)
        frame = np.full((360, 640, 3), 140, dtype=np.uint8)
        with TemporaryDirectory() as directory:
            model = Path(directory) / "hand_landmarker.task"
            model.write_bytes(b"mock")
            with patch.dict(sys.modules, {"cv2": cv2, "mediapipe": fake_mp}):
                with HandTrackingEngine(model, dominant_hand="auto", enable_dynamic_roi=False, onset_confirm_frames=1) as tracker:
                    obs1, _ = tracker.detect(frame, 10_000_000, 480)
                    obs2, _ = tracker.detect(frame, 40_000_000, 480)

        self.assertTrue(obs1.detected)
        self.assertAlmostEqual(obs1.landmarks[9][0], 0.25, places=3)
        self.assertEqual(obs1.handedness, "right")
        # Must stay locked on hand A (~0.27), NOT jump to hand B (0.78)!
        self.assertTrue(obs2.two_hands_detected)
        self.assertAlmostEqual(obs2.landmarks[9][0], 0.27, places=3)
        self.assertAlmostEqual(obs2.secondary_landmarks[9][0], 0.78, places=3)
        self.assertEqual(obs2.handedness, "right")

    def test_dominant_hand_lock_prefers_selected_hand_and_ignores_opposite_hand(self):
        import cv2

        left_hand = _make_hand_pts(0.22, 0.50)
        right_hand = _make_hand_pts(0.74, 0.50)
        frames_results = [
            # Both hands present, Left is at index 0 -> dominant_hand="right" must pick Right
            SimpleNamespace(
                hand_landmarks=[left_hand, right_hand],
                handedness=[
                    [SimpleNamespace(category_name="Left", score=0.95)],
                    [SimpleNamespace(category_name="Right", score=0.92)],
                ],
            ),
            # Only opposite (Left) hand present far from prior lock -> must NOT hijack primary
            SimpleNamespace(
                hand_landmarks=[left_hand],
                handedness=[[SimpleNamespace(category_name="Left", score=0.96)]],
            ),
        ]
        call_idx = {"i": 0}

        def detect_fn(image, ts):
            res = frames_results[call_idx["i"]]
            call_idx["i"] += 1
            return res

        fake_mp = _fake_mediapipe(detect_fn)
        frame = np.full((360, 640, 3), 140, dtype=np.uint8)
        with TemporaryDirectory() as directory:
            model = Path(directory) / "hand_landmarker.task"
            model.write_bytes(b"mock")
            with patch.dict(sys.modules, {"cv2": cv2, "mediapipe": fake_mp}):
                with HandTrackingEngine(model, dominant_hand="right", enable_dynamic_roi=False, onset_confirm_frames=1) as tracker:
                    obs_both, _ = tracker.detect(frame, 10_000_000, 480)
                    obs_left_only, _ = tracker.detect(frame, 40_000_000, 480)

        self.assertTrue(obs_both.detected)
        self.assertAlmostEqual(obs_both.landmarks[9][0], 0.74, places=3)
        self.assertEqual(obs_both.handedness, "right")
        self.assertFalse(obs_left_only.detected)

    def test_duplicate_overlapping_hand_suppressed_to_single_hand(self):
        import cv2

        # MediaPipe returns two overlapping detections of the same single hand
        hand_high = _make_hand_pts(0.50, 0.50, spread=0.05)
        hand_dup = _make_hand_pts(0.53, 0.51, spread=0.05)
        hand_far = _make_hand_pts(0.80, 0.50, spread=0.05)
        frames_results = [
            SimpleNamespace(
                hand_landmarks=[hand_dup, hand_high],
                handedness=[
                    [SimpleNamespace(category_name="Left", score=0.61)],
                    [SimpleNamespace(category_name="Right", score=0.93)],
                ],
            ),
            # Two genuinely separate hands MUST still both be preserved
            SimpleNamespace(
                hand_landmarks=[hand_high, hand_far],
                handedness=[
                    [SimpleNamespace(category_name="Right", score=0.94)],
                    [SimpleNamespace(category_name="Left", score=0.91)],
                ],
            ),
        ]
        call_idx = {"i": 0}

        def detect_fn(image, ts):
            res = frames_results[call_idx["i"]]
            call_idx["i"] += 1
            return res

        fake_mp = _fake_mediapipe(detect_fn)
        frame = np.full((360, 640, 3), 140, dtype=np.uint8)
        with TemporaryDirectory() as directory:
            model = Path(directory) / "hand_landmarker.task"
            model.write_bytes(b"mock")
            with patch.dict(sys.modules, {"cv2": cv2, "mediapipe": fake_mp}):
                with HandTrackingEngine(model, dominant_hand="auto", enable_dynamic_roi=False, onset_confirm_frames=1) as tracker:
                    obs_dup, _ = tracker.detect(frame, 10_000_000, 480)
                    obs_two, _ = tracker.detect(frame, 40_000_000, 480)

        self.assertTrue(obs_dup.detected)
        self.assertFalse(obs_dup.two_hands_detected)
        self.assertEqual(obs_dup.secondary_landmarks, ())
        # Higher-confidence duplicate (0.93, Right at x=0.50) wins over lower-confidence (0.61)
        self.assertEqual(obs_dup.handedness, "right")
        self.assertAlmostEqual(obs_dup.landmarks[9][0], 0.50, places=3)
        # Distinct hands remain two_hands_detected=True
        self.assertTrue(obs_two.two_hands_detected)
        self.assertAlmostEqual(obs_two.secondary_landmarks[9][0], 0.80, places=3)

    def test_world_landmarks_extracted_and_hybrid_pinch_stabilizes_tilt_and_z_overlap(self):
        import cv2

        world_raw = [SimpleNamespace(x=x, y=y, z=z) for x, y, z in _make_world_pts(0.015)]
        nan_world = list(world_raw)
        nan_world[4] = SimpleNamespace(x=float("nan"), y=0.0, z=0.0)
        frames_results = [
            SimpleNamespace(
                hand_landmarks=[_make_hand_pts(0.5, 0.5)],
                hand_world_landmarks=[world_raw],
            ),
            SimpleNamespace(
                hand_landmarks=[_make_hand_pts(0.5, 0.5)],
                hand_world_landmarks=[nan_world],
            ),
        ]
        call_idx = {"i": 0}

        def detect_fn(image, ts):
            res = frames_results[call_idx["i"]]
            call_idx["i"] += 1
            return res

        fake_mp = _fake_mediapipe(detect_fn)
        frame = np.full((360, 640, 3), 140, dtype=np.uint8)
        with TemporaryDirectory() as directory:
            model = Path(directory) / "hand_landmarker.task"
            model.write_bytes(b"mock")
            with patch.dict(sys.modules, {"cv2": cv2, "mediapipe": fake_mp}):
                with HandTrackingEngine(model, enable_dynamic_roi=False, onset_confirm_frames=1) as tracker:
                    obs_ok, _ = tracker.detect(frame, 10_000_000, 480)
                    obs_nan, _ = tracker.detect(frame, 40_000_000, 480)

        self.assertEqual(len(obs_ok.world_landmarks), 21)
        self.assertAlmostEqual(obs_ok.world_landmarks[0][1], 0.09, places=5)
        self.assertEqual(obs_nan.world_landmarks, ())

        # Pure V0.6-style 2D pinch ratio: 3D world_landmarks noise MUST have zero effect.
        tight_3d = _make_world_pts(0.005, palm_m=0.09)
        noisy_z_3d = _make_world_pts(0.0, palm_m=0.09, z_gap_m=0.090)
        obs_pinch = _pinch_obs_2d_3d(10, 0.18, world_landmarks=noisy_z_3d)
        r_2d_only = pinch_ratio(obs_pinch.landmarks, 16 / 9)
        r_with_noisy_3d = pinch_ratio(obs_pinch.landmarks, 16 / 9, world_landmarks=noisy_z_3d)
        r_with_tight_3d = pinch_ratio(obs_pinch.landmarks, 16 / 9, world_landmarks=tight_3d)
        self.assertAlmostEqual(r_with_noisy_3d, r_2d_only, places=6)
        self.assertAlmostEqual(r_with_tight_3d, r_2d_only, places=6)

        # GestureEngine starts immediately on 2D pinch and stays unbroken despite severe 3D Z jitter
        engine = GestureEngine(mirror=False)
        engine.update(_pinch_obs_2d_3d(0, 0.65, world_landmarks=tight_3d))
        engine.update(_pinch_obs_2d_3d(10, 0.18, world_landmarks=noisy_z_3d))
        ev_start = engine.update(_pinch_obs_2d_3d(40, 0.18, world_landmarks=noisy_z_3d))
        self.assertEqual([e.kind for e in ev_start], ["begin", "point"])
        self.assertTrue(engine.active)
        for ms in (70, 100, 130):
            ev_jitter = engine.update(
                _pinch_obs_2d_3d(ms, 0.18, x=0.52 + (ms - 70) * 0.0005, world_landmarks=noisy_z_3d)
            )
            self.assertEqual([e.kind for e in ev_jitter], ["point"])
            self.assertTrue(engine.active)
        ev_end = engine.update(_pinch_obs_2d_3d(160, 0.54, world_landmarks=tight_3d))
        self.assertEqual([e.kind for e in ev_end], ["end"])
        self.assertFalse(engine.active)

    def test_active_stroke_lock_prevents_second_hand_hijack_and_suppresses_secondary(self):
        import cv2

        hand_a1 = _make_hand_pts(0.25, 0.50)
        hand_a2 = _make_hand_pts(0.27, 0.51)
        hand_b = _make_hand_pts(0.78, 0.50)
        frames_results = [
            # Frame 1: single writing hand A (Right)
            SimpleNamespace(
                hand_landmarks=[hand_a1],
                handedness=[[SimpleNamespace(category_name="Right", score=0.95)]],
            ),
            # Frame 2 (stroke locked): hand B enters at index 0 labeled Right, while A flickers to Left
            SimpleNamespace(
                hand_landmarks=[hand_b, hand_a2],
                handedness=[
                    [SimpleNamespace(category_name="Right", score=0.96)],
                    [SimpleNamespace(category_name="Left", score=0.90)],
                ],
            ),
            # Frame 3 (stroke locked): hand A briefly occluded, only far hand B visible -> MUST NOT jump to B
            SimpleNamespace(
                hand_landmarks=[hand_b],
                handedness=[[SimpleNamespace(category_name="Right", score=0.96)]],
            ),
            # Frame 4 (unlocked after stroke ends): both hands visible -> two_hands_detected works again
            SimpleNamespace(
                hand_landmarks=[hand_a2, hand_b],
                handedness=[
                    [SimpleNamespace(category_name="Right", score=0.95)],
                    [SimpleNamespace(category_name="Left", score=0.94)],
                ],
            ),
        ]
        call_idx = {"i": 0}

        def detect_fn(image, ts):
            res = frames_results[call_idx["i"]]
            call_idx["i"] += 1
            return res

        fake_mp = _fake_mediapipe(detect_fn)
        frame = np.full((360, 640, 3), 140, dtype=np.uint8)
        with TemporaryDirectory() as directory:
            model = Path(directory) / "hand_landmarker.task"
            model.write_bytes(b"mock")
            with patch.dict(sys.modules, {"cv2": cv2, "mediapipe": fake_mp}):
                with HandTrackingEngine(model, dominant_hand="right", enable_dynamic_roi=False, onset_confirm_frames=1) as tracker:
                    obs1, _ = tracker.detect(frame, 10_000_000, 480)
                    tracker.set_stroke_lock(True)
                    obs2, _ = tracker.detect(frame, 40_000_000, 480)
                    obs3, _ = tracker.detect(frame, 70_000_000, 480)
                    tracker.set_stroke_lock(False)
                    obs4, _ = tracker.detect(frame, 100_000_000, 480)

        self.assertTrue(obs1.detected)
        # Frame 2 stayed locked on hand A (~0.27) despite handedness flicker, and suppressed secondary
        self.assertTrue(obs2.detected)
        self.assertAlmostEqual(obs2.landmarks[9][0], 0.27, places=3)
        self.assertFalse(obs2.two_hands_detected)
        self.assertEqual(obs2.secondary_landmarks, ())
        # Frame 3 refused to jump to far hand B while writing hand A was occluded
        self.assertFalse(obs3.detected)
        # Frame 4 after unlock restored normal two-hand detection
        self.assertTrue(obs4.detected)
        self.assertTrue(obs4.two_hands_detected)

    def test_idle_roi_refreshes_full_frame_promptly_and_detects_second_hand_after_stroke_end(self):
        import cv2

        # Simulate active stroke under dynamic ROI, then stroke end -> immediate full-frame scan finds hand 2
        hand_a = _make_hand_pts(0.28, 0.45)
        hand_a_roi = _make_hand_pts(0.50, 0.50)
        hand_b = _make_hand_pts(0.75, 0.50)
        frames_results = [
            SimpleNamespace(hand_landmarks=[hand_a]),          # Frame 1 (full): builds ROI around hand A
            SimpleNamespace(hand_landmarks=[hand_a_roi]),      # Frame 2 (locked, ROI): stays focused on hand A
            SimpleNamespace(hand_landmarks=[hand_a, hand_b]),  # Frame 3 (unlocked -> immediate full frame): finds hand B!
            SimpleNamespace(hand_landmarks=[hand_a, hand_b]),  # Frame 4 (full while 2 hands visible): keeps hand B
        ]
        call_idx = {"i": 0}

        def detect_fn(image, ts):
            res = frames_results[call_idx["i"]]
            call_idx["i"] += 1
            return res

        fake_mp = _fake_mediapipe(detect_fn)
        frame = np.full((720, 1280, 3), 140, dtype=np.uint8)
        with TemporaryDirectory() as directory:
            model = Path(directory) / "hand_landmarker.task"
            model.write_bytes(b"mock")
            with patch.dict(sys.modules, {"cv2": cv2, "mediapipe": fake_mp}):
                with HandTrackingEngine(model, enable_dynamic_roi=True, enable_low_light=False, onset_confirm_frames=1) as tracker:
                    obs1, _ = tracker.detect(frame, 10_000_000, 480)
                    tracker.set_stroke_lock(True)
                    obs2, _ = tracker.detect(frame, 40_000_000, 480)
                    roi_while_locked = tracker.last_roi
                    # Stroke ends -> set_stroke_lock(False) immediately clears ROI for next frame
                    tracker.set_stroke_lock(False)
                    obs3, _ = tracker.detect(frame, 70_000_000, 480)
                    roi_after_unlock = tracker.last_roi
                    obs4, _ = tracker.detect(frame, 100_000_000, 480)
                    roi_two_hands = tracker.last_roi

        self.assertTrue(obs1.detected)
        self.assertIsNotNone(roi_while_locked)
        self.assertFalse(obs2.two_hands_detected)
        self.assertIsNone(roi_after_unlock)
        self.assertTrue(obs3.two_hands_detected)
        self.assertEqual(len(obs3.secondary_landmarks), 21)
        self.assertAlmostEqual(obs3.secondary_landmarks[9][0], 0.75, places=3)
        # While 2 hands remain visible, ROI stays disabled so both hands stay continuously tracked
        self.assertIsNone(roi_two_hands)
        self.assertTrue(obs4.two_hands_detected)

        # Nearby distinct hands (e.g., palm_dist=0.12, non-overlapping) MUST NOT be deduplicated
        from geoair.tracking import _HandCandidate, _deduplicate_candidates, _palm_center

        pts_left = tuple((p.x, p.y) for p in _make_hand_pts(0.42, 0.50, spread=0.03))
        pts_right = tuple((p.x, p.y) for p in _make_hand_pts(0.54, 0.50, spread=0.03))
        cands = [
            _HandCandidate(0, pts_left, (), (), "left", 0.92, _palm_center(pts_left), pts_left),
            _HandCandidate(1, pts_right, (), (), "right", 0.90, _palm_center(pts_right), pts_right),
        ]
        self.assertEqual(len(_deduplicate_candidates(cands)), 2)

    def test_hand_detection_confidence_and_two_frame_onset_blocks_single_frame_ghost(self):
        import cv2
        from geoair.tracking import ONSET_REACQUIRE_GRACE_FRAMES

        captured_opts = {}
        ghost_chin = _make_hand_pts(0.20, 0.25)
        ghost_far = _make_hand_pts(0.82, 0.72)
        real_hand_1 = _make_hand_pts(0.55, 0.50)
        real_hand_2 = _make_hand_pts(0.57, 0.51)
        real_hand_3 = _make_hand_pts(0.59, 0.52)

        step_results = [
            SimpleNamespace(hand_landmarks=[ghost_chin]),  # Frame 1: 1-frame face/chin ghost
            SimpleNamespace(hand_landmarks=[]),            # Frame 2: gone -> MUST NOT publish
            SimpleNamespace(hand_landmarks=[ghost_chin]),  # Frame 3: ghost at A
            SimpleNamespace(hand_landmarks=[ghost_far]),   # Frame 4: inconsistent jump to far B -> resets streak
            SimpleNamespace(hand_landmarks=[]),            # Frame 5: gone -> MUST NOT publish
            SimpleNamespace(hand_landmarks=[real_hand_1]), # Frame 6: real hand onset frame 1 -> withheld
            SimpleNamespace(hand_landmarks=[real_hand_2]), # Frame 7: real hand onset frame 2 -> detected=True
            SimpleNamespace(hand_landmarks=[real_hand_3]), # Frame 8: already confirmed -> zero extra delay
        ]
        # Extended absence (> ONSET_REACQUIRE_GRACE_FRAMES) resets confirmation so a fresh
        # 1-frame ghost afterward is suppressed again.
        step_results.extend(
            SimpleNamespace(hand_landmarks=[]) for _ in range(ONSET_REACQUIRE_GRACE_FRAMES + 1)
        )
        step_results.append(SimpleNamespace(hand_landmarks=[ghost_chin]))

        idx = {"n": 0}

        def detect_fn(image, ts):
            res = step_results[idx["n"]]
            idx["n"] += 1
            return res

        fake_mp = _fake_mediapipe(detect_fn)
        orig_opts = fake_mp.tasks.vision.HandLandmarkerOptions

        def record_opts(**kw):
            captured_opts.update(kw)
            return orig_opts(**kw)

        fake_mp.tasks.vision.HandLandmarkerOptions = record_opts
        frame = np.full((360, 640, 3), 140, dtype=np.uint8)
        outputs = []
        with TemporaryDirectory() as directory:
            model = Path(directory) / "hand_landmarker.task"
            model.write_bytes(b"mock")
            with patch.dict(sys.modules, {"cv2": cv2, "mediapipe": fake_mp}):
                with HandTrackingEngine(model, enable_dynamic_roi=False) as tracker:
                    for step in range(len(step_results)):
                        obs, _ = tracker.detect(frame, (step + 1) * 33_000_000, 480)
                        outputs.append(obs)

        self.assertAlmostEqual(captured_opts["min_hand_detection_confidence"], 0.48, places=4)
        self.assertAlmostEqual(captured_opts["min_hand_presence_confidence"], 0.40, places=4)
        self.assertAlmostEqual(captured_opts["min_tracking_confidence"], 0.26, places=4)
        # Frames 1-6 (including single-frame ghost & inconsistent jump & first onset frame) are suppressed
        for k in range(6):
            self.assertFalse(outputs[k].detected, f"Expected frame {k + 1} suppressed")
        # Frame 7 confirms real hand cleanly, frame 8 follows with zero extra delay
        self.assertTrue(outputs[6].detected)
        self.assertAlmostEqual(outputs[6].landmarks[9][0], 0.57, places=3)
        self.assertTrue(outputs[7].detected)
        self.assertAlmostEqual(outputs[7].landmarks[9][0], 0.59, places=3)
        # Single-frame ghost after extended absence is suppressed again
        self.assertFalse(outputs[-1].detected)


class DynamicRoiAndLowLightTests(unittest.TestCase):
    def test_roi_coordinate_remapping_is_exact(self):
        roi = (320, 180, 960, 540)  # exactly centered 50% crop of 1280x720
        roi_pts = ((0.0, 0.0), (0.5, 0.5), (1.0, 1.0))
        roi_depths = (-0.10, -0.04, 0.02)
        full_pts, full_depths = remap_roi_landmarks(roi_pts, roi_depths, roi, (1280, 720))
        self.assertEqual(full_pts, ((0.25, 0.25), (0.5, 0.5), (0.75, 0.75)))
        self.assertAlmostEqual(full_depths[0], -0.05)
        self.assertAlmostEqual(full_depths[1], -0.02)
        self.assertAlmostEqual(full_depths[2], 0.01)

    def test_dynamic_roi_crops_around_hand_remaps_and_falls_back_on_loss(self):
        import cv2

        observed_input_shapes = []
        # Frame 1 (full 1280x720): hand centered at (0.30, 0.40)
        # Frame 2 (ROI crop): model reports hand at center (0.50, 0.50) of ROI
        # Frame 3 (ROI crop): hand lost -> triggers immediate ROI reset
        # Frame 4 (full frame again): hand detected
        step_results = [
            SimpleNamespace(hand_landmarks=[_make_hand_pts(0.30, 0.40)]),
            SimpleNamespace(hand_landmarks=[_make_hand_pts(0.50, 0.50)]),
            SimpleNamespace(hand_landmarks=[]),
            SimpleNamespace(hand_landmarks=[_make_hand_pts(0.70, 0.50)]),
        ]
        idx = {"n": 0}

        def detect_fn(image, ts):
            observed_input_shapes.append(image.data.shape[:2])
            res = step_results[idx["n"]]
            idx["n"] += 1
            return res

        fake_mp = _fake_mediapipe(detect_fn)
        frame = np.full((720, 1280, 3), 150, dtype=np.uint8)
        with TemporaryDirectory() as directory:
            model = Path(directory) / "hand_landmarker.task"
            model.write_bytes(b"mock")
            with patch.dict(sys.modules, {"cv2": cv2, "mediapipe": fake_mp}):
                with HandTrackingEngine(model, enable_dynamic_roi=True, enable_low_light=False, onset_confirm_frames=1) as tracker:
                    obs1, _ = tracker.detect(frame, 10_000_000, 480)
                    roi_frame1 = tracker.last_roi
                    obs2, _ = tracker.detect(frame, 40_000_000, 480)
                    roi_frame2 = tracker.last_roi
                    obs3, _ = tracker.detect(frame, 70_000_000, 480)
                    obs4, _ = tracker.detect(frame, 100_000_000, 480)
                    roi_frame4 = tracker.last_roi

        self.assertIsNone(roi_frame1)
        self.assertIsNotNone(roi_frame2)
        x0, y0, x1, y1 = roi_frame2
        expected_cx = (x0 + 0.5 * (x1 - x0)) / 1280.0
        expected_cy = (y0 + 0.5 * (y1 - y0)) / 720.0
        self.assertTrue(obs2.detected)
        self.assertAlmostEqual(obs2.landmarks[9][0], expected_cx, places=5)
        self.assertAlmostEqual(obs2.landmarks[9][1], expected_cy, places=5)
        self.assertFalse(obs3.detected)
        # After miss on frame 3, frame 4 must immediately run full-frame (last_roi is None)
        self.assertIsNone(roi_frame4)
        self.assertTrue(obs4.detected)
        self.assertAlmostEqual(obs4.landmarks[9][0], 0.70, places=5)

    def test_low_light_clahe_skips_bright_frames_and_enhances_dark_frames(self):
        import cv2

        bright = np.full((240, 320, 3), 150, dtype=np.uint8)
        out_bright, did_bright = enhance_low_light_rgb(bright, cv2)
        self.assertFalse(did_bright)
        self.assertIs(out_bright, bright)

        # Dark image with subtle hand-like brightness variation
        dark = np.full((240, 320, 3), 24, dtype=np.uint8)
        dark[80:160, 110:210] = 48
        out_dark, did_dark = enhance_low_light_rgb(dark, cv2)
        self.assertTrue(did_dark)
        self.assertEqual(out_dark.shape, dark.shape)
        self.assertEqual(out_dark.dtype, np.uint8)
        self.assertGreater(float(out_dark.mean()), float(dark.mean()) + 15.0)

        # Verify through HandTrackingEngine.detect()
        fake_mp = _fake_mediapipe(lambda img, ts: SimpleNamespace(hand_landmarks=[]))
        with TemporaryDirectory() as directory:
            model = Path(directory) / "hand_landmarker.task"
            model.write_bytes(b"mock")
            with patch.dict(sys.modules, {"cv2": cv2, "mediapipe": fake_mp}):
                with HandTrackingEngine(model, enable_dynamic_roi=False, enable_low_light=True) as tracker:
                    tracker.detect(bright, 10_000_000, 320)
                    self.assertFalse(tracker.last_low_light_enhanced)
                    tracker.detect(dark, 40_000_000, 320)
                    self.assertTrue(tracker.last_low_light_enhanced)


class FastWritingDropoutPredictionTests(unittest.TestCase):
    def test_one_euro_predict_damps_and_clamps_displacement(self):
        filt = OneEuroFilter(min_cutoff=1.85, beta=0.015)
        self.assertIsNone(filt.predict(10_000_000))
        filt.update((100.0, 200.0), 0)
        filt.update((200.0, 200.0), 33_000_000)
        filt.update((300.0, 200.0), 66_000_000)
        filt.update((400.0, 200.0), 99_000_000)  # steady ~3030 px/s
        pred = filt.predict(132_000_000, damping=0.65, max_displacement=120.0)
        self.assertIsNotNone(pred)
        self.assertGreater(pred[0], 420.0)
        self.assertLessEqual(pred[0], 520.0)
        # Huge horizon clamps cleanly to max_displacement
        pred_clamped = filt.predict(500_000_000, damping=1.0, max_horizon_s=1.0, max_displacement=80.0)
        self.assertAlmostEqual(pred_clamped[0] - 400.0, 80.0, places=3)

    def test_fast_motion_blur_dropout_bridges_along_velocity_while_opposite_jump_resets(self):
        engine = GestureEngine(mirror=False)
        # Arm and start fast rightward stroke (~2350 px/s)
        engine.update(_pinch_obs_2d_3d(0, 0.70, x=0.15))
        engine.update(_pinch_obs_2d_3d(10, 0.18, x=0.15))
        engine.update(_pinch_obs_2d_3d(40, 0.18, x=0.205))  # +70.4 px in 30 ms
        engine.update(_pinch_obs_2d_3d(70, 0.18, x=0.260))  # +70.4 px in 30 ms
        self.assertTrue(engine.active)

        # 1 dropped frame during fast writing (motion blur)
        self.assertEqual(engine.update(HandObservation(100_000_000, BOARD_SIZE)), ())
        self.assertTrue(engine.active)

        # Reappears +140.8 px ahead (> REAPPEAR_RESET_LIMIT=128 px) along exact velocity vector
        self.assertGreater(0.11 * BOARD_SIZE[0], REAPPEAR_RESET_LIMIT)
        resume_ev = engine.update(_pinch_obs_2d_3d(130, 0.18, x=0.370))
        self.assertEqual([e.kind for e in resume_ev], ["point"])
        self.assertTrue(engine.active)

        # Opposite-direction teleport (+150 px backwards) after dropout MUST still reset
        self.assertEqual(engine.update(HandObservation(160_000_000, BOARD_SIZE)), ())
        back_ev = engine.update(_pinch_obs_2d_3d(190, 0.18, x=0.250))
        self.assertEqual([e.kind for e in back_ev], ["end"])
        self.assertFalse(engine.active)

    def test_hand_loss_and_bottom_exit_never_extend_tail_via_predict(self):
        from geoair.drawing import StrokeEngine

        # 1) Rapid downward hand drop toward bottom border closes cleanly without appending edge plunge
        engine, strokes = GestureEngine(mirror=False), StrokeEngine()
        for ms, y, ratio in (
            (0, 0.40, 0.70),
            (10, 0.45, 0.18),
            (40, 0.50, 0.18),
            (70, 0.60, 0.18),
            (100, 0.72, 0.18),
        ):
            for ev in engine.update(_pinch_obs_2d_3d(ms, ratio, x=0.50, y=y)):
                strokes.handle(ev, engine.thresholds[0])
        self.assertTrue(engine.active)

        # Plunge to y=0.985 (rapid downward exit off camera bottom >= 0.975)
        exit_evs = engine.update(_pinch_obs_2d_3d(130, 0.18, x=0.50, y=0.985))
        self.assertEqual([e.kind for e in exit_evs], ["end"])
        self.assertFalse(engine.active)
        for ev in exit_evs:
            strokes.handle(ev, engine.thresholds[0])
        self.assertEqual(len(strokes.strokes), 1)
        # No sample should have been pulled down near the bottom (0.985 * 720 = 709 px)
        self.assertTrue(all(s.point[1] < 560.0 for s in strokes.strokes[0].samples))

        # 2) Hand disappearing right at bottom edge (y=0.98 >= 0.975) immediately ends cleanly without predicting
        engine2 = GestureEngine(mirror=False)
        for ms, y, ratio in ((0, 0.80, 0.70), (10, 0.88, 0.18), (40, 0.93, 0.18), (70, 0.98, 0.18)):
            engine2.update(_pinch_obs_2d_3d(ms, ratio, x=0.50, y=y))
        self.assertTrue(engine2.active)
        miss_evs = engine2.update(HandObservation(100_000_000, BOARD_SIZE))
        self.assertEqual([e.kind for e in miss_evs], ["end"])
        self.assertIsNone(miss_evs[0].point)
        self.assertFalse(engine2.active)

        # 3) Hand disappearing in interior emits ZERO point events during loss frames and closes cleanly at end
        engine3 = GestureEngine(mirror=False)
        for ms, y, ratio in ((0, 0.30, 0.70), (10, 0.35, 0.18), (40, 0.45, 0.18), (70, 0.55, 0.18)):
            engine3.update(_pinch_obs_2d_3d(ms, ratio, x=0.50, y=y))
        self.assertTrue(engine3.active)
        loss_events = []
        for ms in (100, 130, 160, 190, 220):
            loss_events.extend(engine3.update(HandObservation(ms * 1_000_000, BOARD_SIZE)))
        self.assertEqual([e.kind for e in loss_events], ["end"])
        self.assertFalse(any(e.kind == "point" for e in loss_events))
        self.assertFalse(engine3.active)

    def test_bottom_edge_optical_flow_fallback_only_active_in_index_mode_while_stroke_locked(self):
        import cv2
        from geoair.tracking import OPTICAL_FLOW_MAX_FRAMES

        def make_textured_frame(tip_nx: float, tip_ny: float, w: int = 640, h: int = 360):
            img = np.full((h, w, 3), 24, dtype=np.uint8)
            cx = int(round(tip_nx * w))
            cy = int(round(tip_ny * h))
            # Draw a high-contrast textured fingertip circle so PyrLK tracks its shift accurately
            cv2.circle(img, (cx, cy), 18, (215, 190, 170), -1)
            cv2.circle(img, (cx - 5, cy - 4), 5, (45, 45, 45), -1)
            cv2.circle(img, (cx + 6, cy + 5), 4, (255, 255, 255), -1)
            cv2.line(img, (cx - 10, cy + 6), (cx + 10, cy - 6), (80, 90, 240), 2)
            return img

        def make_hand_at(tip_nx: float, tip_ny: float):
            pts = _make_hand_pts(tip_nx, tip_ny + 0.08)
            pts[8] = SimpleNamespace(x=tip_nx, y=tip_ny, z=-0.02)
            return pts

        # 1) Index mode + stroke_locked + bottom region (y=0.78 >= 0.68): PyrLK bridges MediaPipe miss & recovers
        mp_queue = [
            SimpleNamespace(hand_landmarks=[make_hand_at(0.45, 0.78)]),  # Frame 1: MediaPipe hit
            SimpleNamespace(hand_landmarks=[]),                           # Frame 2: MediaPipe lost -> LK tracks shift
            SimpleNamespace(hand_landmarks=[]),                           # Frame 3: MediaPipe lost -> LK tracks shift
            SimpleNamespace(hand_landmarks=[make_hand_at(0.51, 0.78)]),  # Frame 4: MediaPipe recovers immediately
        ]
        idx = {"i": 0}

        def detect_fn(image, ts):
            res = mp_queue[idx["i"]] if idx["i"] < len(mp_queue) else SimpleNamespace(hand_landmarks=[])
            idx["i"] += 1
            return res

        fake_mp = _fake_mediapipe(detect_fn)
        f1 = make_textured_frame(0.45, 0.78)
        f2 = make_textured_frame(0.47, 0.78)
        f3 = make_textured_frame(0.49, 0.78)
        f4 = make_textured_frame(0.51, 0.78)

        with TemporaryDirectory() as directory:
            model = Path(directory) / "hand_landmarker.task"
            model.write_bytes(b"mock")
            with patch.dict(sys.modules, {"cv2": cv2, "mediapipe": fake_mp}):
                with HandTrackingEngine(
                    model,
                    enable_dynamic_roi=False,
                    enable_low_light=False,
                    onset_confirm_frames=1,
                    tracking_mode="index",
                ) as tracker:
                    obs1, _ = tracker.detect(f1, 10_000_000, 480)
                    self.assertTrue(obs1.detected)
                    self.assertFalse(tracker.last_optical_flow_used)

                    tracker.set_stroke_lock(True)
                    obs2, _ = tracker.detect(f2, 40_000_000, 480)
                    self.assertTrue(obs2.detected)
                    self.assertTrue(tracker.last_optical_flow_used)
                    self.assertGreater(obs2.landmarks[8][0], obs1.landmarks[8][0] + 0.01)

                    obs3, _ = tracker.detect(f3, 70_000_000, 480)
                    self.assertTrue(obs3.detected)
                    self.assertTrue(tracker.last_optical_flow_used)
                    self.assertGreater(obs3.landmarks[8][0], obs2.landmarks[8][0] + 0.01)

                    # MediaPipe recovery resets optical flow cleanly
                    obs4, _ = tracker.detect(f4, 100_000_000, 480)
                    self.assertTrue(obs4.detected)
                    self.assertFalse(tracker.last_optical_flow_used)
                    self.assertAlmostEqual(obs4.landmarks[8][0], 0.51, places=4)

                    # Exceeding OPTICAL_FLOW_MAX_FRAMES (36) stops fallback cleanly
                    last_of_obs = None
                    for step in range(OPTICAL_FLOW_MAX_FRAMES + 1):
                        last_of_obs, _ = tracker.detect(f4, (130 + step * 30) * 1_000_000, 480)
                    self.assertFalse(last_of_obs.detected)
                    self.assertFalse(tracker.last_optical_flow_used)

        # 2) Pinch mode (even with stroke_locked=True at y=0.78) MUST NEVER activate optical flow fallback
        idx["i"] = 0
        with TemporaryDirectory() as directory:
            model = Path(directory) / "hand_landmarker.task"
            model.write_bytes(b"mock")
            with patch.dict(sys.modules, {"cv2": cv2, "mediapipe": fake_mp}):
                with HandTrackingEngine(
                    model,
                    enable_dynamic_roi=False,
                    enable_low_light=False,
                    onset_confirm_frames=1,
                    tracking_mode="pinch",
                ) as tracker:
                    obs1, _ = tracker.detect(f1, 10_000_000, 480)
                    self.assertTrue(obs1.detected)
                    tracker.set_stroke_lock(True)
                    obs2, _ = tracker.detect(f2, 40_000_000, 480)
                    self.assertFalse(obs2.detected)
                    self.assertFalse(tracker.last_optical_flow_used)

        # 3) Index mode while NOT stroke_locked (passive) or above y=0.68 MUST NOT activate fallback
        idx["i"] = 0
        with TemporaryDirectory() as directory:
            model = Path(directory) / "hand_landmarker.task"
            model.write_bytes(b"mock")
            with patch.dict(sys.modules, {"cv2": cv2, "mediapipe": fake_mp}):
                with HandTrackingEngine(
                    model,
                    enable_dynamic_roi=False,
                    enable_low_light=False,
                    onset_confirm_frames=1,
                    tracking_mode="index",
                ) as tracker:
                    obs1, _ = tracker.detect(f1, 10_000_000, 480)
                    self.assertTrue(obs1.detected)
                    tracker.set_stroke_lock(False)
                    obs2, _ = tracker.detect(f2, 40_000_000, 480)
                    self.assertFalse(obs2.detected)
                    self.assertFalse(tracker.last_optical_flow_used)

        mp_upper = [
            SimpleNamespace(hand_landmarks=[make_hand_at(0.45, 0.40)]),
            SimpleNamespace(hand_landmarks=[]),
        ]
        upper_i = {"i": 0}
        fake_mp_upper = _fake_mediapipe(lambda _img, _ts: mp_upper[upper_i.__setitem__("i", upper_i["i"] + 1) or upper_i["i"] - 1])
        fu1 = make_textured_frame(0.45, 0.40)
        fu2 = make_textured_frame(0.47, 0.40)
        with TemporaryDirectory() as directory:
            model = Path(directory) / "hand_landmarker.task"
            model.write_bytes(b"mock")
            with patch.dict(sys.modules, {"cv2": cv2, "mediapipe": fake_mp_upper}):
                with HandTrackingEngine(
                    model,
                    enable_dynamic_roi=False,
                    enable_low_light=False,
                    onset_confirm_frames=1,
                    tracking_mode="index",
                ) as tracker:
                    obs1, _ = tracker.detect(fu1, 10_000_000, 480)
                    self.assertTrue(obs1.detected)
                    tracker.set_stroke_lock(True)
                    obs2, _ = tracker.detect(fu2, 40_000_000, 480)
                    self.assertFalse(obs2.detected)
                    self.assertFalse(tracker.last_optical_flow_used)

    def test_pinch_to_open_palm_transition_blocks_accidental_begin(self):
        engine = GestureEngine(mirror=False, palm_eraser=True)
        # Arm, draw, and release cleanly
        engine.update(_pinch_obs_2d_3d(0, 0.70, x=0.40))
        engine.update(_pinch_obs_2d_3d(10, 0.18, x=0.40))
        engine.update(_pinch_obs_2d_3d(40, 0.18, x=0.42))
        self.assertTrue(engine.active)

        # Rapid release (fast_opening cuts below hard end, then fingers spread open)
        ev1 = engine.update(_pinch_obs_2d_3d(56, 0.366, x=0.43))
        ev2 = engine.update(_pinch_obs_2d_3d(72, 0.394, x=0.44))
        self.assertEqual([e.kind for e in ev2], ["end"])
        self.assertFalse(engine.active)

        # Immediate wobble back to 0.26 while fingers are still transitioning MUST NOT emit begin
        for ms, ratio in ((88, 0.26), (118, 0.28), (148, 0.34)):
            evs = engine.update(_pinch_obs_2d_3d(ms, ratio, x=0.45))
            self.assertFalse(any(e.kind == "begin" for e in evs))
            self.assertFalse(engine.active)

    def test_isotropic_one_euro_filter_equal_lag_on_diagonal(self):
        filt = OneEuroFilter(min_cutoff=1.2, beta=0.04, deadband=0.0)
        filt.update((100.0, 100.0), 0)
        p1 = filt.update((140.0, 110.0), 33_000_000)
        # Both axes share the exact same isotropic alpha -> ratio (p1_x-100)/(p1_y-100) equals (40/10)=4.0
        dx = p1[0] - 100.0
        dy = p1[1] - 100.0
        self.assertAlmostEqual(dx / dy, 4.0, places=5)

    def test_fast_drawing_damps_single_frame_spike_and_renders_smooth_curve(self):
        from geoair.drawing import StrokeEngine

        # 1) Fast rightward writing with a single-frame +48 px perpendicular motion-blur spike:
        # OneEuroFilter damps the off-axis spike substantially while keeping the stroke unbroken.
        engine = GestureEngine(mirror=False, min_cutoff=1.20, beta=0.032)
        strokes = StrokeEngine()

        def feed(ms, x, y, ratio=0.18):
            evs = engine.update(_pinch_obs_2d_3d(ms, ratio, x=x, y=y))
            for ev in evs:
                strokes.handle(ev, engine.thresholds[0])
            return evs

        feed(0, 0.20, 0.50, ratio=0.70)  # arm
        feed(10, 0.20, 0.50, ratio=0.18)
        feed(40, 0.23, 0.50, ratio=0.18)
        feed(70, 0.27, 0.50, ratio=0.18)
        feed(100, 0.31, 0.50, ratio=0.18)
        self.assertTrue(engine.active)

        # Single-frame lateral spike (+48 px downward in Y: 0.50 -> 0.567) at fast speed
        spike_y_px = 0.567 * BOARD_SIZE[1]
        base_y_px = 0.50 * BOARD_SIZE[1]
        spike_evs = feed(133, 0.35, 0.567, ratio=0.18)
        self.assertEqual([e.kind for e in spike_evs], ["point"])
        self.assertTrue(engine.active)
        # Damped Y deviation must be significantly smaller than the raw +48 px spike
        raw_dev = abs(spike_y_px - base_y_px)
        damped_dev = abs(spike_evs[0].point[1] - base_y_px)
        self.assertLess(damped_dev, raw_dev * 0.72)

        # Next frame resumes true path cleanly without breaking stroke
        resume_evs = feed(166, 0.39, 0.50, ratio=0.18)
        self.assertEqual([e.kind for e in resume_evs], ["point"])
        self.assertTrue(engine.active)
        feed(200, 0.41, 0.50, ratio=0.60)
        self.assertEqual(len(strokes.strokes), 1)

        # 2) Verify _build_smooth_path curves smoothly across widely spaced fast-stroke vertices
        if find_spec("PySide6") is not None:
            from geoair.raster import _build_smooth_path

            wide_pts = [(100.0, 300.0), (180.0, 220.0), (260.0, 300.0)]
            path = _build_smooth_path(wide_pts)
            # Midpoint of the quadratic Bezier arc (t=0.5 between (140,260) and (220,260) with ctrl (180,220))
            # sits smoothly at y=240, NOT a sharp pointy corner at y=220.
            arc_mid = path.pointAtPercent(0.5)
            self.assertAlmostEqual(arc_mid.x(), 180.0, delta=6.0)
            self.assertGreater(arc_mid.y(), 230.0)
            self.assertLess(arc_mid.y(), 255.0)

    def test_open_palm_rejects_pinch_with_extended_other_fingers(self):
        from geoair.geometry import is_open_palm

        pts = [(0.5, 0.5)] * 21
        pts[0] = (0.5, 0.70)
        pts[9] = (0.5, 0.50)
        pts[5], pts[17] = (0.44, 0.50), (0.56, 0.50)
        pts[6], pts[8] = (0.44, 0.40), (0.44, 0.30)
        pts[10], pts[12] = (0.48, 0.38), (0.48, 0.26)
        pts[14], pts[16] = (0.52, 0.39), (0.52, 0.28)
        pts[18], pts[20] = (0.56, 0.42), (0.56, 0.34)
        pts[3] = (0.40, 0.45)
        # Thumb touching index tip (pinch!) must NOT be classified as open palm
        pts[4] = (0.45, 0.30)
        self.assertFalse(is_open_palm(tuple(pts), 16 / 9))
        # Thumb spread clearly away from index tip IS an open palm
        pts[4] = (0.34, 0.44)
        self.assertTrue(is_open_palm(tuple(pts), 16 / 9))

    def test_slight_pinch_release_and_repinch_starts_second_stroke_without_hazir_lock(self):
        from geoair.drawing import StrokeEngine

        for pinch_start, pinch_end in ((0.30, 0.40), (0.40, 0.56)):
            with self.subTest(thresholds=(pinch_start, pinch_end)):
                engine = GestureEngine(
                    mirror=False,
                    pinch_start=pinch_start,
                    pinch_end=pinch_end,
                )
                strokes = StrokeEngine()

                def step(obs):
                    evs = engine.update(obs)
                    for ev in evs:
                        strokes.handle(ev, engine.thresholds[0])
                    return evs

                # Arm & draw Stroke 1
                step(_pinch_obs_2d_3d(0, pinch_end + 0.12, x=0.35))
                step(_pinch_obs_2d_3d(10, 0.18, x=0.35))
                ev_s1 = step(_pinch_obs_2d_3d(40, 0.18, x=0.37))
                self.assertEqual([e.kind for e in ev_s1], ["begin", "point"])
                self.assertTrue(engine.active)

                # Slightly separate fingers (below hard pinch_end via fast_opening -> cuts stroke)
                mid_r1 = pinch_start + 0.70 * (pinch_end - pinch_start)
                mid_r2 = pinch_start + 0.96 * (pinch_end - pinch_start)
                step(_pinch_obs_2d_3d(56, mid_r1, x=0.38))
                ev_end = step(_pinch_obs_2d_3d(72, mid_r2, x=0.39))
                self.assertEqual([e.kind for e in ev_end], ["end"])
                self.assertFalse(engine.active)
                self.assertTrue(engine.armed)

                # Without ever opening wide past pinch_end, pinch shut again after short pause -> Stroke 2 starts!
                step(_pinch_obs_2d_3d(150, 0.20, x=0.42))
                ev_s2 = step(_pinch_obs_2d_3d(180, 0.20, x=0.44))
                self.assertEqual([e.kind for e in ev_s2], ["begin", "point"])
                self.assertTrue(engine.active)
                self.assertEqual(len(strokes.strokes), 1)
                self.assertIsNotNone(strokes.active)

        # Also verify natural side/pencil grip (thumb pressing against index DIP pad 7->8
        # with other 3 fingers curled) starts cleanly without needing wide open palm
        w, h = BOARD_SIZE
        aspect = w / h

        def _pencil_grip_obs(ms, thumb_dx, thumb_y_off, x=0.5):
            pts = [(x, 0.6)] * 21
            pts[0] = (x, 0.70)
            pts[9] = (x, 0.50)  # palm = 0.20
            pts[5] = (x - 0.04 / aspect, 0.50)
            pts[6] = (x - 0.04 / aspect, 0.44)
            pts[7] = (x - 0.04 / aspect, 0.415)
            pts[8] = (x - 0.04 / aspect, 0.38)  # i_ext = 0.32 / 0.26 = 1.23 (< 1.28)
            # Curled middle, ring, pinky (natural pencil grip, NOT a closed fist)
            for mcp, pip, tip, bx in ((9, 10, 12, 0.0), (13, 14, 16, 0.04), (17, 18, 20, 0.08)):
                pts[mcp] = (x + bx / aspect, 0.50)
                pts[pip] = (x + bx / aspect, 0.44)
                pts[tip] = (x + bx / aspect, 0.52)
            pts[4] = (x - 0.04 / aspect + thumb_dx / aspect, 0.38 + thumb_y_off)
            return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))

        grip_engine = GestureEngine(mirror=False)
        grip_engine.update(_pencil_grip_obs(0, 0.08, 0.12))  # open
        self.assertTrue(grip_engine.armed)
        # Thumb pressed to DIP pad: tip_dist/palm = 0.309 (> 0.30), hold_dist/palm = 0.228 (<= 0.26)
        grip_engine.update(_pencil_grip_obs(20, 0.015, 0.054))
        grip_ev = grip_engine.update(_pencil_grip_obs(55, 0.015, 0.054))
        self.assertEqual([e.kind for e in grip_ev], ["begin", "point"])
        self.assertTrue(grip_engine.active)


@unittest.skipUnless(find_spec("PySide6"), "PySide6-Essentials kurulu değil.")
class DominantHandUiSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_dominant_hand_setting_persists_and_reloads(self):
        from geoair.ui import MainWindow

        with TemporaryDirectory() as directory:
            cfg_path = Path(directory) / "geoair_settings.json"
            win1 = MainWindow(auto_scan=False, settings_path=cfg_path)
            try:
                self.assertEqual(win1.dominant_hand, "auto")
                win1.dominant_hand_buttons["right"].click()
                self.assertEqual(win1.dominant_hand, "right")
                self.assertTrue(win1.dominant_hand_buttons["right"].isChecked())
                self.assertFalse(win1.dominant_hand_buttons["auto"].isChecked())
            finally:
                win1.close()

            saved = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertEqual(saved.get("dominant_hand"), "right")

            win2 = MainWindow(auto_scan=False, settings_path=cfg_path)
            try:
                self.assertEqual(win2.dominant_hand, "right")
                self.assertTrue(win2.dominant_hand_buttons["right"].isChecked())
            finally:
                win2.close()

    def test_two_hand_zoom_blocked_when_guide_none_or_single_hand_drawing_active(self):
        from geoair.gestures import PenEvent
        from geoair.ui import MainWindow

        def _pinched_hand(cx: float, cy: float, pinch_ratio: float = 0.20):
            pts = [(cx, cy)] * 21
            pts[0] = (cx, cy + 0.09)
            pts[9] = (cx, cy - 0.09)
            half_d = (0.18 * pinch_ratio) * 0.5
            pts[4] = (cx - half_d, cy)
            pts[8] = (cx + half_d, cy)
            return tuple(pts)

        class _FakeOutput:
            def __init__(self):
                self.items = []

            def drain(self):
                out, self.items = self.items, []
                return out, 0

        class _FakeSession:
            def __init__(self):
                self.alive = True
                self.stroke_locked = False
                self.output = _FakeOutput()
                self.frames = SimpleNamespace(overwritten=0, take=lambda: None, peek=lambda: None)

            def set_stroke_lock(self, locked: bool):
                self.stroke_locked = bool(locked)

            def status(self):
                return None, None

            def shutdown(self):
                pass

            def join(self, _timeout=0.0):
                return True

        win = MainWindow(auto_scan=False, settings_path=None)
        try:
            session = _FakeSession()
            win.session = session
            win.board.set_guide("none")
            win.board.clear_background_image()

            # 1) When guide == "none" and no bg image, 2 pinched hands MUST NOT trigger zoom or open axes!
            for i in range(7):
                obs = HandObservation(
                    (i + 1) * 30_000_000,
                    BOARD_SIZE,
                    _pinched_hand(0.30 - i * 0.01, 0.50),
                    (),
                    _pinched_hand(0.70 + i * 0.01, 0.50),
                )
                session.output.items = [obs]
                win._tick()
            self.assertEqual(win.board.guide, "none")
            self.assertEqual(win.board.two_hand_zoom_text, "")
            self.assertFalse(win._two_hand_zoom.active)

            # 2) When guide == "axes" but a single-hand stroke is active, two-hand zoom MUST NOT hijack it!
            win.board.set_guide("axes")
            win.drawing.handle(PenEvent("begin", 250_000_000, (400.0, 300.0), 0.18), 0.28)
            self.assertIsNotNone(win.drawing.active)
            for i in range(7):
                obs = HandObservation(
                    (10 + i) * 30_000_000,
                    BOARD_SIZE,
                    _pinched_hand(0.30, 0.50),
                    (),
                    _pinched_hand(0.70, 0.50),
                )
                session.output.items = [obs]
                win._tick()
            self.assertFalse(win._two_hand_zoom.active)
            self.assertEqual(win.board.two_hand_zoom_text, "")
            self.assertIsNotNone(win.drawing.active)
            self.assertTrue(session.stroke_locked)
            win.drawing.finish()
            win.gesture.reset()

            # 3) With guide == "axes" and no active stroke, requires 5 stable frames before activating zoom
            start_scale = win.board.guide_scale
            for i in range(4):
                obs = HandObservation(
                    (20 + i) * 30_000_000,
                    BOARD_SIZE,
                    _pinched_hand(0.35, 0.50),
                    (),
                    _pinched_hand(0.65, 0.50),
                )
                session.output.items = [obs]
                win._tick()
                self.assertFalse(session.stroke_locked)
                self.assertFalse(win._two_hand_zoom.active)
            # Frame 5 locks anchor; Frame 6 spreads hands apart -> scales cleanly
            session.output.items = [
                HandObservation(24 * 30_000_000, BOARD_SIZE, _pinched_hand(0.35, 0.50), (), _pinched_hand(0.65, 0.50))
            ]
            win._tick()
            self.assertTrue(win._two_hand_zoom.active)
            session.output.items = [
                HandObservation(25 * 30_000_000, BOARD_SIZE, _pinched_hand(0.20, 0.50), (), _pinched_hand(0.80, 0.50))
            ]
            win._tick()
            self.assertGreater(win.board.guide_scale, start_scale)
        finally:
            win.session = None
            win.close()
