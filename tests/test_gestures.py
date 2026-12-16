from importlib.util import find_spec
import json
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
from geoair.geometry import Fit, finger_posture, pinch_ratio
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
        # 1a. Clearly open hand (>= end + margin = 0.50) cuts instantly in one frame
        engine = GestureEngine()
        for ms, ratio in ((0, 0.7), (10, 0.18), (38, 0.18)):
            engine.update(_pinch_obs(ms, ratio))
        self.assertTrue(engine.active)

        end_ev = engine.update(_pinch_obs(54, 0.52))
        self.assertEqual([e.kind for e in end_ev], ["end"])
        self.assertTrue(end_ev[0].opening)
        self.assertFalse(engine.active)

        # 1b. Borderline release (0.40 <= ratio < 0.50) freezes the pen, next frame confirms the cut
        engine_b = GestureEngine()
        for ms, ratio in ((0, 0.7), (10, 0.18), (38, 0.18)):
            engine_b.update(_pinch_obs(ms, ratio))
        self.assertEqual(engine_b.update(_pinch_obs(54, 0.41)), ())
        self.assertTrue(engine_b.active)
        confirm_ev = engine_b.update(_pinch_obs(70, 0.42))
        self.assertEqual([e.kind for e in confirm_ev], ["end"])
        self.assertTrue(confirm_ev[0].opening)
        self.assertFalse(engine_b.active)

        # 2. Single-frame sub-threshold spike does NOT falsely cut an active stroke
        engine2 = GestureEngine()
        for ms, ratio in ((0, 0.7), (10, 0.18), (38, 0.18)):
            engine2.update(_pinch_obs(ms, ratio))
        self.assertTrue(engine2.active)
        spike_ev = engine2.update(_pinch_obs(54, 0.29))
        self.assertEqual([e.kind for e in spike_ev], ["point"])
        self.assertTrue(engine2.active)
        recover_ev = engine2.update(_pinch_obs(70, 0.19))
        self.assertEqual([e.kind for e in recover_ev], ["point"])
        self.assertTrue(engine2.active)

        # 3. Two consecutive fast-opening frames cut cleanly below hard end threshold
        engine3 = GestureEngine(pinch_start=0.28, pinch_end=0.38)
        for ms, ratio in ((0, 0.7), (10, 0.18), (38, 0.18)):
            engine3.update(_pinch_obs(ms, ratio))
        self.assertTrue(engine3.active)
        ev_open1 = engine3.update(_pinch_obs(54, 0.346))
        self.assertEqual([e.kind for e in ev_open1], ["point"])
        self.assertTrue(engine3.active)
        ev_open2 = engine3.update(_pinch_obs(70, 0.372))
        self.assertEqual([e.kind for e in ev_open2], ["end"])
        self.assertTrue(ev_open2[0].opening)
        self.assertFalse(engine3.active)

    def test_fist_guard_blocks_draw_and_5_open_carry_fist_return_leaves_only_5(self):
        from geoair.geometry import is_fist

        def _pinch_skel(ms, x, y, pinched=True, fist=False):
            obs = _pose_obs(
                ms,
                index_ext=not fist,
                middle_ext=not fist,
                ring_ext=not fist,
                pinky_ext=not fist,
                x=x,
                y=y + 0.38,
            )
            pts = list(obs.landmarks)
            if pinched or fist:
                # Place thumb tip close to index tip (simulates touching thumb in pinch or fist)
                pts[4] = (pts[8][0] + 0.015, pts[8][1])
            else:
                pts[4] = (pts[8][0] - 0.12, pts[8][1] + 0.06)
            return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))

        fist_sample = _pinch_skel(0, 0.3, 0.4, pinched=True, fist=True)
        self.assertTrue(is_fist(fist_sample.landmarks, 16 / 9))

        engine, strokes = GestureEngine(mirror=False), StrokeEngine()

        def step(obs):
            for ev in engine.update(obs):
                strokes.handle(ev, engine.thresholds[0])

        # Arm with open hand
        step(_pinch_skel(0, 0.25, 0.25, pinched=False, fist=False))
        # Draw digit '5' with pinched extended index
        pts_5 = [
            (0.28, 0.25), (0.24, 0.25), (0.24, 0.34),
            (0.29, 0.36), (0.29, 0.44), (0.23, 0.46),
        ]
        t = 10
        step(_pinch_skel(t, pts_5[0][0], pts_5[0][1], pinched=True, fist=False))
        t += 30
        for px, py in pts_5:
            step(_pinch_skel(t, px, py, pinched=True, fist=False))
            t += 25
        self.assertTrue(engine.active)

        # Open fingers ("C" / release) and carry hand right
        step(_pinch_skel(t, 0.45, 0.40, pinched=False, fist=False))
        self.assertFalse(engine.active)
        t += 30
        step(_pinch_skel(t, 0.65, 0.40, pinched=False, fist=False))
        t += 30

        # Make a fist (thumb near curled index tip -> small 2D ratio!) and sweep left
        for fx in (0.60, 0.48, 0.35, 0.22):
            step(_pinch_skel(t, fx, 0.42, pinched=True, fist=True))
            self.assertFalse(engine.active)
            t += 30

        # Only the original '5' stroke exists — zero drag or fist smear lines
        self.assertEqual(len(strokes.strokes), 1)
        self.assertIsNone(strokes.active)

        # Also: while active and ratio <= end (fingers still pinched), a brief/momentary fist reading
        # must NOT freeze or cut the stroke and must keep armed=True; opening fingers ends cleanly.
        step(_pinch_skel(t, 0.25, 0.25, pinched=False, fist=False))
        t += 20
        step(_pinch_skel(t, 0.25, 0.25, pinched=True, fist=False))
        t += 30
        step(_pinch_skel(t, 0.28, 0.25, pinched=True, fist=False))
        self.assertTrue(engine.active)
        samples_before_fist = len(strokes.active.stable) + len(strokes.active.tail)
        for _ in range(4):
            t += 30
            step(_pinch_skel(t, 0.30, 0.26, pinched=True, fist=True))
            self.assertTrue(engine.active)
            self.assertTrue(engine.armed)
            self.assertFalse(engine.last_fist)
        self.assertGreater(len(strokes.active.stable) + len(strokes.active.tail), samples_before_fist)
        t += 30
        step(_pinch_skel(t, 0.32, 0.26, pinched=False, fist=False))
        self.assertFalse(engine.active)
        self.assertEqual(len(strokes.strokes), 2)

    def test_single_frame_noise_and_brief_fist_do_not_split_stroke(self):
        # Real-camera pattern: one noisy frame reads 0.36-0.37 (or collapses into a fist) mid-letter.
        engine, strokes = GestureEngine(mirror=False), StrokeEngine()

        def step(obs):
            for ev in engine.update(obs):
                strokes.handle(ev, engine.thresholds[0])

        for ms, x, ratio in ((0, 0.30, 0.7), (10, 0.30, 0.2), (40, 0.31, 0.2), (73, 0.32, 0.21)):
            step(_pinch_obs(ms, ratio, x=x))
        self.assertTrue(engine.active)
        # Single borderline spike (0.40 <= ratio < 0.50), then back to a firm pinch -> same stroke continues
        step(_pinch_obs(106, 0.38, x=0.33))
        self.assertTrue(engine.active)
        for ms, x in ((140, 0.34), (173, 0.35), (206, 0.36)):
            step(_pinch_obs(ms, 0.19, x=x))
        self.assertTrue(engine.active)
        self.assertEqual(len(strokes.strokes), 0)
        # Deliberate opening ends it
        step(_pinch_obs(240, 0.6, x=0.36))
        self.assertFalse(engine.active)
        self.assertEqual(len(strokes.strokes), 1)

    def test_front_facing_pencil_grip_not_classified_as_fist(self):
        from geoair.geometry import is_fist

        # Natural front-facing pencil grip: all four fingers gently curled (ext ~0.95-1.00)
        # must NOT be mistaken for a closed fist, while a deeply tucked fist still triggers.
        obs = _pose_obs(0, index_ext=False, middle_ext=False, ring_ext=False, pinky_ext=False, x=0.5, y=0.75)
        self.assertTrue(is_fist(obs.landmarks, BOARD_SIZE[0] / BOARD_SIZE[1]))

        pts = list(obs.landmarks)
        palm = 0.20
        aspect = BOARD_SIZE[0] / BOARD_SIZE[1]
        # PIP is at y - palm - 0.09 = 0.46; place tips at y - palm - 0.08 -> ext ~0.97
        for bx, tip_idx in ((-0.05, 8), (0.00, 12), (0.05, 16), (0.10, 20)):
            pts[tip_idx] = (0.5 + bx / aspect, 0.75 - palm - 0.08)
        self.assertFalse(is_fist(tuple(pts), aspect))

    def test_dip_pad_contact_preserves_active_stroke_without_false_open_start(self):
        w, h = BOARD_SIZE
        aspect = w / h

        def _dip_obs(ms, thumb_y_offset, thumb_dx=0.0, index_tip_dy=0.30, x=0.5):
            pts = [(x, 0.6)] * 21
            pts[0] = (x, 0.70)
            pts[9] = (x, 0.50)  # palm = 0.20
            pts[5] = (x - 0.04 / aspect, 0.50)
            pts[6] = (x - 0.04 / aspect, 0.44)  # d(0,6) ~ 0.26
            tip_y = 0.70 - index_tip_dy
            pts[8] = (x - 0.04 / aspect, tip_y)
            pts[7] = (x - 0.04 / aspect, 0.5 * (0.44 + tip_y))
            pts[4] = (x - 0.04 / aspect + thumb_dx / aspect, tip_y + thumb_y_offset)
            return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))

        engine = GestureEngine(mirror=False)
        # Arm and start clean pinch (tip-to-tip ratio ~0.10)
        engine.update(_dip_obs(0, 0.14))
        engine.update(_dip_obs(10, 0.02))
        engine.update(_dip_obs(40, 0.02))
        self.assertTrue(engine.active)

        # Medium thumb-on-DIP posture with tip_ratio < pinch_end (0.312 < 0.34) preserves stroke for 1-3 frames,
        # while clearly separated fingertips (tip_ratio = 0.42 >= 0.34) cuts within 2 frames even if hold_distance is small.
        for ms in (70, 100, 130):
            ev = engine.update(_dip_obs(ms, thumb_y_offset=0.042, thumb_dx=0.036))
            self.assertEqual([e.kind for e in ev], ["point"])
            self.assertTrue(engine.active)

        dip_cut = []
        dip_cut.extend(engine.update(_dip_obs(160, thumb_y_offset=0.06, thumb_dx=0.06)))
        dip_cut.extend(engine.update(_dip_obs(190, thumb_y_offset=0.06, thumb_dx=0.06)))
        self.assertEqual([e.kind for e in dip_cut], ["end"])
        self.assertFalse(engine.active)

        # Inactive hand with extended index (iExt ~1.38) and tip-to-tip ratio 0.38 does NOT falsely start drawing
        for ms in (220, 250, 280):
            ev = engine.update(_dip_obs(ms, thumb_y_offset=0.076, index_tip_dy=0.36))
            self.assertEqual(ev, ())
            self.assertFalse(engine.active)

    def test_bottom_edge_palm_foreshortening_does_not_split_active_stroke(self):
        w, h = BOARD_SIZE
        aspect = w / h

        def _palm_obs(ms, palm_dy, tip_gap):
            pts = [(0.5, 0.6)] * 21
            pts[0] = (0.5, 0.6 + palm_dy)
            pts[9] = (0.5, 0.6)
            pts[8] = (0.5, 0.5)
            pts[4] = (0.5 + tip_gap / aspect, 0.5)
            return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))

        engine = GestureEngine(mirror=False)
        engine.update(_palm_obs(0, 0.20, 0.14))
        engine.update(_palm_obs(10, 0.20, 0.04))
        engine.update(_palm_obs(40, 0.20, 0.04))
        self.assertTrue(engine.active)

        # Moderate wrist foreshortening shrinks palm 0.20 -> 0.165 while tip_gap=0.048 (tip_ratio = 0.291 >= 0.29):
        # 1-5 frames stay active (no momentary split), while a 6th consecutive frame triggers sustained-open cut
        for ms in (70, 100, 130, 160, 190):
            ev = engine.update(_palm_obs(ms, 0.165, 0.048))
            self.assertEqual([e.kind for e in ev], ["point"])
            self.assertTrue(engine.active)

        end_ev = engine.update(_palm_obs(220, 0.165, 0.048))
        self.assertEqual([e.kind for e in end_ev], ["end"])
        self.assertFalse(engine.active)

    def test_closing_back_borderline_spike_recovers_while_steady_borderline_cuts(self):
        engine = GestureEngine(mirror=False)
        for ms, ratio in ((0, 0.70), (10, 0.18), (40, 0.18)):
            engine.update(_pinch_obs(ms, ratio))
        self.assertTrue(engine.active)

        # Single-frame borderline spike that drops right back below release threshold recovers
        self.assertEqual(engine.update(_pinch_obs(70, 0.41)), ())
        self.assertTrue(engine.active)

        resume_ev = engine.update(_pinch_obs(100, 0.20))
        self.assertEqual([e.kind for e in resume_ev], ["point"])
        self.assertTrue(engine.active)

        # Two consecutive frames >= pinch_end ALWAYS cut cleanly on the 2nd frame
        self.assertEqual(engine.update(_pinch_obs(130, 0.39)), ())
        self.assertTrue(engine.active)
        end_ev = engine.update(_pinch_obs(160, 0.385))
        self.assertEqual([e.kind for e in end_ev], ["end"])
        self.assertFalse(engine.active)

    def test_fist_disarms_pinch_so_unfolding_fist_leaves_zero_marks(self):
        def _hand(ms, ratio, fist=False, x=0.5):
            obs = _pose_obs(
                ms,
                index_ext=not fist,
                middle_ext=not fist,
                ring_ext=not fist,
                pinky_ext=not fist,
                x=x,
                y=0.75,
            )
            pts = list(obs.landmarks)
            palm = 0.20
            aspect = BOARD_SIZE[0] / BOARD_SIZE[1]
            pts[4] = (pts[8][0] + (ratio * palm) / aspect, pts[8][1])
            return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))

        engine = GestureEngine(mirror=False)
        # Arm with open hand, then close into a true fist -> engine disarms
        engine.update(_hand(0, 0.65, fist=False))
        self.assertTrue(engine.armed)
        engine.update(_hand(20, 0.20, fist=True))
        self.assertFalse(engine.armed)
        self.assertFalse(engine.active)

        # Unfolding fist where tips momentarily brush within pinch start threshold for 60 ms -> 0 events
        for ms in (45, 75, 105):
            ev = engine.update(_hand(ms, 0.18, fist=False))
            self.assertEqual(ev, ())
            self.assertFalse(engine.active)

        # Open hand clearly re-arms; then a firm pinch starts normally
        engine.update(_hand(135, 0.55, fist=False))
        self.assertTrue(engine.armed)
        engine.update(_hand(165, 0.18, fist=False))
        ev = engine.update(_hand(195, 0.18, fist=False))
        self.assertEqual([e.kind for e in ev], ["begin", "point"])
        self.assertTrue(engine.active)

    def test_marginal_flyby_overlap_and_fast_drift_do_not_trigger_false_start(self):
        engine = GestureEngine(mirror=False)
        engine.update(_pinch_obs(0, 0.70, x=0.20))

        # 1. Shallow marginal graze (0.28 in 0.26..0.30) lasting only 28 ms does NOT start (< 55 ms)
        self.assertEqual(engine.update(_pinch_obs(10, 0.28, x=0.20)), ())
        self.assertEqual(engine.update(_pinch_obs(38, 0.28, x=0.20)), ())
        self.assertFalse(engine.active)
        self.assertEqual(engine.update(_pinch_obs(70, 0.55, x=0.20)), ())
        self.assertFalse(engine.active)

        # 2. Fast mid-carry jump (> 75 px) re-anchors confirmation instead of emitting a fly-by dot
        self.assertEqual(engine.update(_pinch_obs(100, 0.18, x=0.20)), ())
        self.assertEqual(engine.update(_pinch_obs(130, 0.18, x=0.26)), ())  # +76.8 px > 75 px
        self.assertFalse(engine.active)
        self.assertEqual(engine.update(_pinch_obs(150, 0.55, x=0.30)), ())
        self.assertFalse(engine.active)

        # 3. Steady pinch starts cleanly
        self.assertEqual(engine.update(_pinch_obs(180, 0.18, x=0.30)), ())
        ev = engine.update(_pinch_obs(210, 0.18, x=0.30))
        self.assertEqual([e.kind for e in ev], ["begin", "point"])
        self.assertTrue(engine.active)

    def test_gentle_multiframe_release_hook_and_opening_surge_trimmed_preserving_3_5(self):
        # A. 3-point 28 px reversing hook over 90 ms with end arriving 70 ms later (borderline freeze)
        drawing_a = StrokeEngine()
        for t_ms, pt, r in (
            (0, (100.0, 100.0), 0.18),
            (30, (140.0, 100.0), 0.18),
            (60, (180.0, 100.0), 0.18),
            (90, (182.0, 100.0), 0.22),
            (120, (174.0, 100.0), 0.32),
            (150, (164.0, 100.0), 0.35),
            (180, (154.0, 100.0), 0.38),
        ):
            kind = "begin" if t_ms == 0 else "point"
            drawing_a.handle(PenEvent(kind, t_ms * 1_000_000, pt, r), 0.30)
        drawing_a.handle(PenEvent("end", 250_000_000, ratio=0.44, opening=True), 0.30)
        self.assertEqual(drawing_a.strokes[0].samples[-1].point, (182.0, 100.0))

        # B. Post-pause 2-point downward opening surge when fingers separate at bottom of '5'
        drawing_b = StrokeEngine()
        for t_ms, pt, r in (
            (0, (740.0, 505.0), 0.20),
            (33, (745.0, 521.0), 0.22),
            (67, (746.2, 525.5), 0.24),
            (100, (753.6, 563.6), 0.39),
            (133, (762.2, 589.4), 0.34),
        ):
            kind = "begin" if t_ms == 0 else "point"
            drawing_b.handle(PenEvent(kind, t_ms * 1_000_000, pt, r), 0.30)
        drawing_b.handle(PenEvent("end", 200_000_000, ratio=0.55, opening=True), 0.30)
        self.assertEqual([s.point for s in drawing_b.strokes[0].samples], [(740.0, 505.0), (745.0, 521.0), (746.2, 525.5)])

    def test_natural_bent_pinch_does_not_split_active_stroke(self):
        def _bent_pinch_obs(ms, x, y, index_bent=False, others="open"):
            obs = _pose_obs(
                ms,
                index_ext=True,
                middle_ext=True,
                ring_ext=True,
                pinky_ext=True,
                x=x,
                y=y + 0.38,
            )
            pts = list(obs.landmarks)
            palm = 0.20
            aspect = BOARD_SIZE[0] / BOARD_SIZE[1]
            # Adjust middle, ring, pinky for either open or lightly curled posture
            if others == "lightly_curled":
                for bx, tip_idx in ((0.00, 12), (0.05, 16), (0.10, 20)):
                    pts[tip_idx] = (x + bx / aspect, y + 0.38 - palm - 0.12)
            # Natural arched index during pinch bends tip closer to wrist than PIP (index_ext < 1.08)
            if index_bent:
                pts[8] = (x - 0.05 / aspect, y + 0.38 - palm - 0.04)
            # Thumb tip stays touching index tip throughout natural pinch
            pts[4] = (pts[8][0] + 0.012, pts[8][1])
            return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))

        for others in ("open", "lightly_curled"):
            with self.subTest(others=others):
                engine, strokes = GestureEngine(mirror=False), StrokeEngine()

                def step(obs):
                    for ev in engine.update(obs):
                        strokes.handle(ev, engine.thresholds[0])

                # Arm with open hand (thumb separated from index tip)
                arm_obs = _pose_obs(
                    0, index_ext=True, middle_ext=True, ring_ext=True, pinky_ext=True, x=0.25, y=0.63
                )
                step(arm_obs)

                # Start natural pinch stroke
                t = 10
                step(_bent_pinch_obs(t, 0.26, 0.25, index_bent=False, others=others))
                t += 30
                for px in (0.28, 0.31, 0.34):
                    step(_bent_pinch_obs(t, px, 0.25, index_bent=False, others=others))
                    t += 20
                self.assertTrue(engine.active)

                # Index finger naturally arches/bends for 3 consecutive frames while pinched
                for px in (0.37, 0.40, 0.43):
                    step(_bent_pinch_obs(t, px, 0.26, index_bent=True, others=others))
                    self.assertTrue(
                        engine.active,
                        f"Natural bent pinch ({others}) split active stroke at x={px}",
                    )
                    t += 20

                # Straighten index again and finish stroke before opening hand
                for px in (0.46, 0.49):
                    step(_bent_pinch_obs(t, px, 0.25, index_bent=False, others=others))
                    self.assertTrue(engine.active)
                    t += 20
                end_obs = _pose_obs(
                    t, index_ext=True, middle_ext=True, ring_ext=True, pinky_ext=True, x=0.50, y=0.63
                )
                step(end_obs)
                self.assertFalse(engine.active)
                self.assertEqual(len(strokes.strokes), 1)
                self.assertGreaterEqual(len(strokes.strokes[0].samples), 7)

    def test_open_hand_carry_and_true_fist_leaves_zero_marks(self):
        def _fist_obs(ms, x, y, fist=False):
            obs = _pose_obs(
                ms,
                index_ext=not fist,
                middle_ext=not fist,
                ring_ext=not fist,
                pinky_ext=not fist,
                x=x,
                y=y + 0.38,
            )
            pts = list(obs.landmarks)
            if fist:
                pts[4] = (pts[8][0] + 0.012, pts[8][1])
            else:
                pts[4] = (pts[8][0] - 0.14, pts[8][1] + 0.06)
            return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))

        engine, strokes = GestureEngine(mirror=False), StrokeEngine()

        def step(obs):
            for ev in engine.update(obs):
                strokes.handle(ev, engine.thresholds[0])

        t = 0
        # Open-hand carry across board
        for hx in (0.20, 0.30, 0.40, 0.50):
            step(_fist_obs(t, hx, 0.30, fist=False))
            self.assertFalse(engine.active)
            t += 25
        # True 4-finger fist tucked into palm swept across board
        for fx in (0.52, 0.56, 0.60, 0.64, 0.68, 0.72):
            step(_fist_obs(t, fx, 0.32, fist=True))
            self.assertFalse(engine.active)
            t += 25
        # Reopen hand
        step(_fist_obs(t, 0.74, 0.32, fist=False))
        self.assertFalse(engine.active)
        self.assertEqual(len(strokes.strokes), 0)
        self.assertIsNone(strokes.active)

    def test_brief_single_frame_dropout_bridges_without_breaking_stroke(self):
        engine = GestureEngine(mirror=False)
        for ms, x, ratio in ((0, 0.3, 0.7), (10, 0.30, 0.18), (38, 0.31, 0.18)):
            engine.update(_pinch_obs(ms, ratio, x=x))
        self.assertTrue(engine.active)

        # 1 missed frame (within 80ms & <=2 frames) preserves active stroke & clears cursor
        miss1 = engine.update(HandObservation(54_000_000, BOARD_SIZE))
        self.assertEqual(miss1, ())
        self.assertIsNone(engine.cursor)
        self.assertTrue(engine.active)
        self.assertTrue(engine.armed)

        # Nearby reappearance resumes smoothly
        resume = engine.update(_pinch_obs(70, 0.18, x=0.32))
        self.assertEqual([e.kind for e in resume], ["point"])
        self.assertTrue(engine.active)

        # Up to 4 consecutive missed frames within 135ms also bridge cleanly
        self.assertEqual(engine.update(HandObservation(100_000_000, BOARD_SIZE)), ())
        self.assertEqual(engine.update(HandObservation(130_000_000, BOARD_SIZE)), ())
        self.assertEqual(engine.update(HandObservation(160_000_000, BOARD_SIZE)), ())
        self.assertEqual(engine.update(HandObservation(190_000_000, BOARD_SIZE)), ())
        self.assertTrue(engine.active)
        resume2 = engine.update(_pinch_obs(205, 0.18, x=0.33))
        self.assertEqual([e.kind for e in resume2], ["point"])
        self.assertTrue(engine.active)

        # Prolonged loss (> 135 ms) ends stroke & resets filter/arm state
        end_ev = engine.update(HandObservation(360_000_000, BOARD_SIZE))
        self.assertEqual([e.kind for e in end_ev], ["end"])
        self.assertFalse(engine.active)
        self.assertFalse(engine.armed)

    def test_far_reappear_after_brief_dropout_resets_without_connecting_line(self):
        engine = GestureEngine(mirror=False)
        for ms, x, ratio in ((0, 0.2, 0.7), (10, 0.20, 0.18), (38, 0.21, 0.18)):
            engine.update(_pinch_obs(ms, ratio, x=x))
        self.assertTrue(engine.active)

        # Single dropped frame, then hand reappears >10% board width away (+0.25*1280 = 320px)
        self.assertEqual(engine.update(HandObservation(54_000_000, BOARD_SIZE)), ())
        far_ev = engine.update(_pinch_obs(70, 0.18, x=0.46))
        self.assertEqual([e.kind for e in far_ev], ["end"])
        self.assertFalse(engine.active)
        self.assertFalse(engine.armed)

    def test_balanced_tail_trim_preserves_3_and_5_end_curve_while_trimming_flings(self):
        # Smooth curved final arc (e.g. bottom curl of '3' or '5') even with moderate ratio (> start_ratio)
        curve_3 = StrokeEngine()
        pts_3 = [
            (100.0, 100.0),
            (122.0, 108.0),
            (136.0, 126.0),
            (134.0, 148.0),
            (118.0, 162.0),
            (98.0, 166.0),
        ]
        curve_3.handle(PenEvent("begin", 0, pts_3[0], 0.18), 0.30)
        for idx, pt in enumerate(pts_3[1:-1], 1):
            curve_3.handle(PenEvent("point", idx * 25_000_000, pt, 0.20), 0.30)
        curve_3.handle(PenEvent("point", 125_000_000, pts_3[-1], 0.34), 0.30)
        curve_3.handle(PenEvent("end", 150_000_000, ratio=0.45, opening=True), 0.30)
        got_3 = [s.point for s in curve_3.strokes[0].samples]
        self.assertEqual(len(got_3), len(pts_3))
        self.assertEqual(got_3[0], pts_3[0])
        self.assertEqual(got_3[-1], pts_3[-1])

        # Single-finger smooth '5' bottom curve also preserved
        curve_5 = StrokeEngine()
        pts_5 = [
            (200.0, 120.0),
            (225.0, 132.0),
            (236.0, 152.0),
            (228.0, 172.0),
            (206.0, 182.0),
            (186.0, 178.0),
        ]
        curve_5.handle(PenEvent("begin", 0, pts_5[0], None), 0.30)
        for idx, pt in enumerate(pts_5[1:], 1):
            curve_5.handle(PenEvent("point", idx * 22_000_000, pt, None), 0.30)
        curve_5.handle(PenEvent("end", 132_000_000, ratio=None, opening=True), 0.30)
        got_5 = [s.point for s in curve_5.strokes[0].samples]
        self.assertEqual(len(got_5), len(pts_5))
        self.assertEqual(got_5[0], pts_5[0])
        self.assertEqual(got_5[-1], pts_5[-1])

        # Reversing small hook still trimmed cleanly
        hook = StrokeEngine()
        hook.handle(PenEvent("begin", 0, (100.0, 100.0), 0.18), 0.30)
        hook.handle(PenEvent("point", 25_000_000, (120.0, 100.0), 0.18), 0.30)
        hook.handle(PenEvent("point", 50_000_000, (140.0, 100.0), 0.18), 0.30)
        hook.handle(PenEvent("point", 70_000_000, (134.0, 100.0), 0.35), 0.30)
        hook.handle(PenEvent("end", 90_000_000, ratio=0.45, opening=True), 0.30)
        self.assertEqual([s.point for s in hook.strokes[0].samples], [(100.0, 100.0), (120.0, 100.0), (140.0, 100.0)])

    def test_tilt_invariant_palm_scale_and_single_finger_brief_dropout(self):
        # Tilted hand where 0->9 foreshortens to 0.06 while palm width 5->17 stays 0.18
        w, h = BOARD_SIZE
        pts = [(0.5, 0.5)] * 21
        pts[0] = (0.5, 0.56)
        pts[9] = (0.5, 0.50)   # d(0,9) = 0.06
        pts[5] = (0.41, 0.50)
        pts[17] = (0.59, 0.50)  # d(5,17) * aspect = 0.32 -> palm >= 0.32 * 1.15 = 0.368
        pts[8] = (0.5, 0.45)
        pts[4] = (0.54, 0.45)   # tip dist ~ 0.04 * 16/9 = 0.071 -> ratio ~ 0.19 (<0.30)
        ratio = pinch_ratio(tuple(pts), w / h)
        self.assertIsNotNone(ratio)
        self.assertLess(ratio, 0.25)

        # Single-finger brief dropout bridges 1 frame & far reappear resets
        engine = GestureEngine(mode="index", mirror=False)
        engine.update(_pose_obs(0, index_ext=True, middle_ext=True))
        engine.update(_pose_obs(10, index_ext=True, x=0.30))
        engine.update(_pose_obs(55, index_ext=True, x=0.31))
        self.assertTrue(engine.active)
        self.assertEqual(engine.update(HandObservation(71_000_000, BOARD_SIZE)), ())
        self.assertTrue(engine.active)
        pts_ev = engine.update(_pose_obs(87, index_ext=True, x=0.32))
        self.assertEqual([e.kind for e in pts_ev], ["point"])
        self.assertEqual(engine.update(HandObservation(103_000_000, BOARD_SIZE)), ())
        far_ev = engine.update(_pose_obs(119, index_ext=True, x=0.60))
        self.assertEqual([e.kind for e in far_ev], ["end"])
        self.assertFalse(engine.active)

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
        obs_3d = _pinch_obs(0, 0.0, z_diff=0.16)
        ratio_3d = pinch_ratio(obs_3d.landmarks, 16 / 9, obs_3d.depths)
        self.assertIsNotNone(ratio_3d)
        self.assertGreater(ratio_3d, 0.50)

        engine = GestureEngine(z_weight=0.38)
        for ms, z in ((0, 0.16), (10, 0.0), (38, 0.0)):
            engine.update(_pinch_obs(ms, 0.0, z_diff=z))
        self.assertTrue(engine.active)
        end_ev = engine.update(_pinch_obs(54, 0.0, z_diff=0.16))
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
                with HandTrackingEngine(model, onset_confirm_frames=1) as tracker:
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
        # Confirm 40ms with only index extended
        self.assertEqual(engine.update(_pose_obs(10, index_ext=True)), ())
        ev = engine.update(_pose_obs(55, index_ext=True, x=0.52))
        self.assertEqual([e.kind for e in ev], ["begin", "point"])
        self.assertTrue(engine.active)

        # Natural slight thumb relaxation stays active
        pt_ev = engine.update(_pose_obs(71, index_ext=True, thumb_spread=0.50, x=0.53))
        self.assertEqual([e.kind for e in pt_ev], ["point"])
        self.assertTrue(engine.active)

        # Opening middle finger (clear_release) cuts cleanly in 2 consecutive frames
        self.assertEqual(engine.update(_pose_obs(87, index_ext=True, middle_ext=True, x=0.54)), ())
        self.assertTrue(engine.active)
        end_ev = engine.update(_pose_obs(103, index_ext=True, middle_ext=True, x=0.54))
        self.assertEqual([e.kind for e in end_ev], ["end"])
        self.assertTrue(end_ev[0].opening)
        self.assertFalse(engine.active)

        # Jump >12% with index starting to curl cuts immediately without emitting point
        engine.update(_pose_obs(120, index_ext=True, x=0.20))
        engine.update(_pose_obs(165, index_ext=True, x=0.22))
        self.assertTrue(engine.active)
        jump_end = engine.update(_pose_obs(181, index_ext=False, x=0.45))
        self.assertEqual([e.kind for e in jump_end], ["end"])
        self.assertFalse(engine.active)

    @staticmethod
    def _custom_ext_obs(
        ms: int,
        x: float = 0.50,
        y: float = 0.75,
        index_ext_ratio: float | None = None,
        middle_ext_ratio: float | None = None,
    ) -> HandObservation:
        obs = _pose_obs(ms, index_ext=True, x=x, y=y)
        pts = list(obs.landmarks)
        aspect = BOARD_SIZE[0] / BOARD_SIZE[1]
        if index_ext_ratio is not None:
            pts[8] = (x - (0.05 * index_ext_ratio) / aspect, y - 0.29 * index_ext_ratio)
        if middle_ext_ratio is not None:
            pts[12] = (x, y - 0.29 * middle_ext_ratio)
        return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))

    def test_single_frame_borderline_noise_does_not_split_index_stroke(self):
        engine, strokes = GestureEngine(mode="index", mirror=False), StrokeEngine()

        def step(obs: HandObservation):
            evs = engine.update(obs)
            for ev in evs:
                strokes.handle(ev, engine.thresholds[0])
            return evs

        # Arm and start stroke after 40ms confirmation
        step(_pose_obs(0, index_ext=True, middle_ext=True, x=0.30))
        step(_pose_obs(10, index_ext=True, x=0.30))
        begin_ev = step(_pose_obs(55, index_ext=True, x=0.31))
        self.assertEqual([e.kind for e in begin_ev], ["begin", "point"])
        self.assertTrue(engine.active)

        # Mild index tilt (index_ext ~ 1.10 >= 1.08) stays active smoothly
        tilt_obs = self._custom_ext_obs(80, x=0.32, index_ext_ratio=1.10)
        tilt_posture = finger_posture(tilt_obs.landmarks, BOARD_SIZE[0] / BOARD_SIZE[1])
        self.assertIsNotNone(tilt_posture)
        self.assertFalse(tilt_posture.release_now)
        tilt_ev = step(tilt_obs)
        self.assertEqual([e.kind for e in tilt_ev], ["point"])
        self.assertTrue(engine.active)

        # 1-3 consecutive borderline middle_ext frames (~1.28 -> release_now=True, clear_release=False) freeze pen
        mid_noise_obs = self._custom_ext_obs(105, x=0.33, middle_ext_ratio=1.28)
        mid_posture = finger_posture(mid_noise_obs.landmarks, BOARD_SIZE[0] / BOARD_SIZE[1])
        self.assertIsNotNone(mid_posture)
        self.assertTrue(mid_posture.release_now)
        self.assertFalse(mid_posture.clear_release)
        self.assertEqual(step(mid_noise_obs), ())
        self.assertEqual(step(self._custom_ext_obs(120, x=0.33, middle_ext_ratio=1.28)), ())
        self.assertTrue(engine.active)
        self.assertTrue(engine._index_release_pending)

        # Next frame returns to normal -> clears pending flag and continues same unbroken stroke
        rec_ev = step(_pose_obs(145, index_ext=True, x=0.34))
        self.assertEqual([e.kind for e in rec_ev], ["point"])
        self.assertTrue(engine.active)
        self.assertFalse(engine._index_release_pending)

        # Single-frame borderline index dip (~1.05 -> release_now=True, clear_release=False) also recovers
        idx_noise_obs = self._custom_ext_obs(170, x=0.35, index_ext_ratio=1.05)
        idx_posture = finger_posture(idx_noise_obs.landmarks, BOARD_SIZE[0] / BOARD_SIZE[1])
        self.assertIsNotNone(idx_posture)
        self.assertTrue(idx_posture.release_now)
        self.assertFalse(idx_posture.clear_release)
        self.assertEqual(step(idx_noise_obs), ())
        self.assertTrue(engine.active)
        rec_ev2 = step(_pose_obs(195, index_ext=True, x=0.36))
        self.assertEqual([e.kind for e in rec_ev2], ["point"])
        self.assertTrue(engine.active)
        self.assertEqual(len(strokes.strokes), 0)

        # Clean finish (2 consecutive clear_release frames) -> single unbroken stroke
        self.assertEqual(step(_pose_obs(220, index_ext=True, middle_ext=True, x=0.37)), ())
        end_ev = step(_pose_obs(245, index_ext=True, middle_ext=True, x=0.37))
        self.assertEqual([e.kind for e in end_ev], ["end"])
        self.assertFalse(engine.active)
        self.assertEqual(len(strokes.strokes), 1)

    def test_four_consecutive_borderline_frames_cleanly_end_index_stroke(self):
        engine = GestureEngine(mode="index", mirror=False)
        engine.update(_pose_obs(0, index_ext=True, middle_ext=True, x=0.40))
        engine.update(_pose_obs(10, index_ext=True, x=0.40))
        engine.update(_pose_obs(45, index_ext=True, x=0.41))
        self.assertTrue(engine.active)

        # Frames 1-3 of borderline middle_ext (~1.28): freeze pen without ending
        for ms, px in ((70, 0.42), (95, 0.425), (120, 0.43)):
            self.assertEqual(engine.update(self._custom_ext_obs(ms, x=px, middle_ext_ratio=1.28)), ())
            self.assertTrue(engine.active)
            self.assertTrue(engine._index_release_pending)

        # Frame 4 of borderline middle_ext (~1.28): cuts cleanly
        end_ev = engine.update(self._custom_ext_obs(145, x=0.435, middle_ext_ratio=1.28))
        self.assertEqual([e.kind for e in end_ev], ["end"])
        self.assertTrue(end_ev[0].opening)
        self.assertFalse(engine.active)
        self.assertFalse(engine._index_release_pending)

    def test_clear_second_finger_opening_cuts_in_two_frames(self):
        engine = GestureEngine(mode="index", mirror=False)
        engine.update(_pose_obs(0, index_ext=True, middle_ext=True, x=0.45))
        engine.update(_pose_obs(10, index_ext=True, x=0.45))
        engine.update(_pose_obs(45, index_ext=True, x=0.46))
        self.assertTrue(engine.active)

        clear_obs1 = self._custom_ext_obs(70, x=0.47, middle_ext_ratio=1.34)
        posture = finger_posture(clear_obs1.landmarks, BOARD_SIZE[0] / BOARD_SIZE[1])
        self.assertIsNotNone(posture)
        self.assertTrue(posture.clear_release)

        # Frame 1 freezes pen (immune to single-frame landmark glitch); Frame 2 cuts cleanly
        self.assertEqual(engine.update(clear_obs1), ())
        self.assertTrue(engine.active)
        end_ev = engine.update(self._custom_ext_obs(95, x=0.475, middle_ext_ratio=1.34))
        self.assertEqual([e.kind for e in end_ev], ["end"])
        self.assertTrue(end_ev[0].opening)
        self.assertFalse(engine.active)

    def test_fast_hand_pass_exceeding_max_start_drift_does_not_start_index_stroke(self):
        engine = GestureEngine(mode="index", mirror=False)
        engine.update(_pose_obs(0, index_ext=True, middle_ext=True, x=0.10))

        # Rapid pass across the board (+0.13 * 1280 = 166.4px > INDEX_MAX_START_DRIFT=140px per step)
        for ms, x in ((10, 0.15), (45, 0.28), (80, 0.41), (115, 0.54)):
            ev = engine.update(_pose_obs(ms, index_ext=True, x=x))
            self.assertEqual(ev, ())
            self.assertFalse(engine.active)

        # Sub-30ms steady dwell does not start yet (115 -> 135 = 20ms < 30ms)
        self.assertEqual(engine.update(_pose_obs(135, index_ext=True, x=0.55)), ())
        self.assertFalse(engine.active)

        # Reaching >= 30ms steady dwell (115 -> 150 = 35ms) starts cleanly (even with gentle motion <= 140px)
        start_ev = engine.update(_pose_obs(150, index_ext=True, x=0.57))
        self.assertEqual([e.kind for e in start_ev], ["begin", "point"])
        self.assertTrue(engine.active)

    def test_bottom_edge_margin_reaches_board_bottom_with_wrist_in_frame(self):
        from geoair.gestures import BOTTOM_EDGE_MARGIN

        # Default bottom margin is 0.0 for exact 1:1 camera-to-board alignment
        self.assertEqual(BOTTOM_EDGE_MARGIN, 0.0)
        engine_1to1 = GestureEngine(mirror=False, active_margin=0.0)
        self.assertEqual(engine_1to1.bottom_margin, 0.0)
        for ms, norm_y in ((10, 0.50), (40, 0.80)):
            engine_1to1.update(_pinch_obs(ms, 0.70, x=0.50, y=norm_y))
            self.assertIsNotNone(engine_1to1.raw_cursor)
            self.assertAlmostEqual(engine_1to1.raw_cursor[0], BOARD_SIZE[0] * 0.50, delta=0.5)
            self.assertAlmostEqual(engine_1to1.raw_cursor[1], BOARD_SIZE[1] * norm_y, delta=0.5)

        # Optional explicit bottom_margin=0.14 still maps y=0.86 to the bottom of the board
        engine = GestureEngine(mirror=False, active_margin=0.0, bottom_margin=0.14)
        engine.update(_pinch_obs(10, 0.70, x=0.50, y=0.86))
        self.assertIsNotNone(engine.raw_cursor)
        self.assertAlmostEqual(engine.raw_cursor[1], float(BOARD_SIZE[1]), delta=0.5)
        self.assertAlmostEqual(engine.raw_cursor[0], BOARD_SIZE[0] * 0.50, delta=0.5)

    def test_wrist_cropped_bottom_edge_pinch_stroke_does_not_break(self):
        from geoair.geometry import pinch_metrics

        w, h = BOARD_SIZE
        aspect = w / h

        def _wrist_obs(ms: int, wrist_y: float, palm_dy: float, tip_gap: float, palm_w: float = 0.14, x: float = 0.50):
            pts = [(x, 0.80)] * 21
            pts[0] = (x, wrist_y)
            pts[9] = (x, wrist_y - palm_dy)
            pts[5] = (x - (palm_w * 0.5) / aspect, wrist_y - palm_dy)
            pts[17] = (x + (palm_w * 0.5) / aspect, wrist_y - palm_dy)
            pts[8] = (x, min(0.88, wrist_y - palm_dy - 0.06))
            pts[4] = (x + tip_gap / aspect, pts[8][1])
            return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))

        # Verify palm_w * 1.35 scale boost when wrist_y > 0.88
        cropped_sample = _wrist_obs(0, wrist_y=0.96, palm_dy=0.08, tip_gap=0.040, palm_w=0.14)
        m = pinch_metrics(cropped_sample.landmarks, aspect, z_weight=0.0)
        self.assertIsNotNone(m)
        self.assertAlmostEqual(m.palm, 0.14 * 1.35, places=4)

        engine = GestureEngine(mirror=False)
        # Arm and start pinch in normal mid-frame region (palm = 0.20)
        engine.update(_wrist_obs(0, wrist_y=0.75, palm_dy=0.20, tip_gap=0.14, palm_w=0.12))
        engine.update(_wrist_obs(10, wrist_y=0.75, palm_dy=0.20, tip_gap=0.04, palm_w=0.12))
        engine.update(_wrist_obs(40, wrist_y=0.75, palm_dy=0.20, tip_gap=0.04, palm_w=0.12))
        self.assertTrue(engine.active)

        # Move smoothly down toward bottom edge (keeping wrist_y <= 0.88 first, then clipping at 0.96)
        engine.update(_wrist_obs(65, wrist_y=0.84, palm_dy=0.20, tip_gap=0.04, palm_w=0.12))
        engine.update(_wrist_obs(90, wrist_y=0.88, palm_dy=0.20, tip_gap=0.04, palm_w=0.12))
        self.assertTrue(engine.active)

        # Now wrist is clipped at bottom border (wrist_y=0.96): d(0,9) collapses to 0.09 and palm_w=0.10,
        # which without the 0.86*_active_palm floor would yield tip_ratio = 0.042 / 0.135 = 0.311 >= pinch_end!
        for ms in (115, 140, 165, 190, 215):
            ev = engine.update(_wrist_obs(ms, wrist_y=0.96, palm_dy=0.09, tip_gap=0.042, palm_w=0.10))
            self.assertEqual([e.kind for e in ev], ["point"])
            self.assertTrue(engine.active)

        # Deliberate opening at bottom edge still releases cleanly
        end_ev = engine.update(_wrist_obs(240, wrist_y=0.96, palm_dy=0.09, tip_gap=0.10, palm_w=0.10))
        self.assertEqual([e.kind for e in end_ev], ["end"])
        self.assertFalse(engine.active)

    def test_wrist_cropped_bottom_edge_single_finger_uses_mcp_fallback_and_stays_stable(self):
        def _cropped_index_obs(ms: int, wrist_y: float = 0.96, middle_open: bool = False, x: float = 0.50):
            obs = _pose_obs(ms, index_ext=True, middle_ext=middle_open, x=x, y=0.96)
            pts = list(obs.landmarks)
            # Simulate wrist squashed/clipped near MCPs at bottom border (wrist_y = 0.96)
            # Shift wrist right up under MCPs so wrist-based d(0, tip)/d(0, pip) would be distorted
            pts[0] = (x, wrist_y)
            for idx in (5, 9, 13, 17):
                pts[idx] = (pts[idx][0], wrist_y - 0.05)
            for idx in (6, 10, 14, 18):
                pts[idx] = (pts[idx][0], wrist_y - 0.14)
            # Extended index tip well above PIP; curled ring/pinky tips close to MCP
            pts[8] = (pts[5][0], wrist_y - 0.23)
            pts[12] = (pts[9][0], wrist_y - (0.23 if middle_open else 0.09))
            pts[16] = (pts[13][0], wrist_y - 0.09)
            pts[20] = (pts[17][0], wrist_y - 0.09)
            pts[2] = (pts[5][0] - 0.03, wrist_y - 0.02)
            pts[3] = (pts[5][0] - 0.05, wrist_y - 0.05)
            pts[4] = (pts[5][0] - 0.04, wrist_y - 0.07)
            return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))

        posture = finger_posture(_cropped_index_obs(0).landmarks, BOARD_SIZE[0] / BOARD_SIZE[1])
        self.assertIsNotNone(posture)
        self.assertTrue(posture.only_index_start)
        self.assertFalse(posture.release_now)

        engine = GestureEngine(mode="index", mirror=False)
        engine.update(_pose_obs(0, index_ext=True, middle_ext=True, x=0.48))
        engine.update(_pose_obs(10, index_ext=True, x=0.48))
        engine.update(_pose_obs(55, index_ext=True, x=0.49))
        self.assertTrue(engine.active)

        # Drawing near bottom border with wrist clipped (wrist_y=0.96) stays unbroken
        for ms, px in ((80, 0.50), (105, 0.51), (130, 0.52)):
            ev = engine.update(_cropped_index_obs(ms, wrist_y=0.96, middle_open=False, x=px))
            self.assertEqual([e.kind for e in ev], ["point"])
            self.assertTrue(engine.active)

        # Opening middle finger while wrist is clipped cuts cleanly in 2 consecutive frames
        self.assertEqual(engine.update(_cropped_index_obs(155, wrist_y=0.96, middle_open=True, x=0.53)), ())
        self.assertTrue(engine.active)
        end_ev = engine.update(_cropped_index_obs(180, wrist_y=0.96, middle_open=True, x=0.53))
        self.assertEqual([e.kind for e in end_ev], ["end"])
        self.assertTrue(end_ev[0].opening)
        self.assertFalse(engine.active)

    def test_wrist_cropped_curled_fingers_with_high_mcp_len_ratio_still_allow_single_index(self):
        from math import hypot

        aspect = BOARD_SIZE[0] / BOARD_SIZE[1]
        x, wrist_y = 0.50, 0.92
        obs = _pose_obs(0, index_ext=True, x=x, y=wrist_y)
        pts = list(obs.landmarks)
        pts[0] = (x, wrist_y)
        # Index straight up: v1=(0, -0.08), v2=(0, -0.08) -> cos=1.0, len_ratio=2.0
        pts[5] = (x - 0.05 / aspect, wrist_y - 0.06)
        pts[6] = (x - 0.05 / aspect, wrist_y - 0.14)
        pts[8] = (x - 0.05 / aspect, wrist_y - 0.22)
        # Curled middle, ring, pinky bent sharply sideways/downward so dm(MCP, TIP)/dm(MCP, PIP) > 1.25
        # while joint cosine <= 0.25 (v1=(0, -0.08), v2=(+0.10, +0.02) -> len_ratio=1.458, cos=-0.196)
        for bx, mcp, pip, tip in (
            (0.00, 9, 10, 12),
            (0.05, 13, 14, 16),
            (0.10, 17, 18, 20),
        ):
            mx, my = x + bx / aspect, wrist_y - 0.06
            pts[mcp] = (mx, my)
            pts[pip] = (mx, my - 0.08)
            pts[tip] = (mx + 0.10 / aspect, my - 0.06)
        # Relaxed curled thumb
        pts[2] = (x - 0.08 / aspect, wrist_y - 0.03)
        pts[3] = (x - 0.10 / aspect, wrist_y - 0.08)
        pts[4] = (x - 0.07 / aspect, wrist_y - 0.07)

        # Verify raw MCP length ratio really exceeds 1.25 for curled middle finger
        dm_pip = hypot((pts[10][0] - pts[9][0]) * aspect, pts[10][1] - pts[9][1])
        dm_tip = hypot((pts[12][0] - pts[9][0]) * aspect, pts[12][1] - pts[9][1])
        self.assertGreater(dm_tip / dm_pip, 1.25)

        posture = finger_posture(tuple(pts), aspect)
        self.assertIsNotNone(posture)
        self.assertTrue(posture.only_index_start)
        self.assertFalse(posture.release_now)

    def test_reappear_beyond_210px_or_near_edge_never_bridges_straight_line(self):
        # 1) Moving right in interior, 1 dropped frame, then reappear 218 px away (> 204.8 px limit) -> reset
        engine = GestureEngine(mirror=False)
        engine.update(_pinch_obs(0, 0.70, x=0.30, y=0.45))
        engine.update(_pinch_obs(10, 0.18, x=0.30, y=0.45))
        engine.update(_pinch_obs(40, 0.18, x=0.34, y=0.45))
        engine.update(_pinch_obs(70, 0.18, x=0.38, y=0.45))
        self.assertTrue(engine.active)
        self.assertEqual(engine.update(HandObservation(100_000_000, BOARD_SIZE)), ())
        self.assertTrue(engine.active)
        far_ev = engine.update(_pinch_obs(130, 0.18, x=0.55, y=0.45))  # +217.6 px > REAPPEAR_MAX_RAW_LIMIT
        self.assertEqual([e.kind for e in far_ev], ["end"])
        self.assertFalse(engine.active)

        # 2) Reappearing near frame edge (x=0.03) after brief loss resets even if distance is small
        engine2 = GestureEngine(mirror=False)
        engine2.update(_pinch_obs(0, 0.70, x=0.10, y=0.45))
        engine2.update(_pinch_obs(10, 0.18, x=0.10, y=0.45))
        engine2.update(_pinch_obs(40, 0.18, x=0.07, y=0.45))
        self.assertTrue(engine2.active)
        self.assertEqual(engine2.update(HandObservation(70_000_000, BOARD_SIZE)), ())
        self.assertTrue(engine2.active)
        edge_ev = engine2.update(_pinch_obs(100, 0.18, x=0.03, y=0.45))  # near left edge, only ~51 px
        self.assertEqual([e.kind for e in edge_ev], ["end"])
        self.assertFalse(engine2.active)

    def test_natural_pinch_027_holds_and_030_cuts_on_sixth_plus_constant_blend_and_locked_defaults(self):
        from geoair.gestures import BOTTOM_EDGE_MARGIN, DEFAULT_PINCH_END, DEFAULT_PINCH_START

        engine = GestureEngine(mirror=False)
        # Verify locked red-line defaults remain untouched
        self.assertEqual(DEFAULT_PINCH_START, 0.25)
        self.assertEqual(DEFAULT_PINCH_END, 0.31)
        self.assertEqual(BOTTOM_EDGE_MARGIN, 0.0)
        self.assertEqual(engine.active_margin, 0.0)
        self.assertEqual(engine.sensitivity, 1.0)
        self.assertEqual(engine.filter.min_cutoff, 0.85)
        self.assertEqual(engine.filter.beta, 0.030)
        self.assertEqual(engine.z_weight, 0.0)
        self.assertEqual(engine.thresholds, (0.25, 0.31))

        # Idle/passive pinch hover uses blend=0.0 (exact 1:1 on landmark[8])
        idle_obs = _pinch_obs(0, 0.70, x=0.40, y=0.45)
        engine.update(idle_obs)
        self.assertAlmostEqual(engine.raw_cursor[0], 0.40 * BOARD_SIZE[0], delta=0.5)
        # First confirm frame (not yet active) also keeps blend=0.0
        engine.update(_pinch_obs(10, 0.20, x=0.40, y=0.45))
        self.assertFalse(engine.active)
        self.assertAlmostEqual(engine.raw_cursor[0], 0.40 * BOARD_SIZE[0], delta=0.5)

        engine.update(_pinch_obs(40, 0.20, x=0.40, y=0.45))
        self.assertTrue(engine.active)
        # Active pinch uses constant blend=0.20 between index[8] and thumb[4]
        obs_tight = _pinch_obs(70, 0.18, x=0.40, y=0.45)
        engine.update(obs_tight)
        expected_x_tight = (0.80 * obs_tight.landmarks[8][0] + 0.20 * obs_tight.landmarks[4][0]) * BOARD_SIZE[0]
        self.assertAlmostEqual(engine.raw_cursor[0], expected_x_tight, delta=0.5)

        # 6 consecutive frames at 0.27 (natural slight relaxation < 0.29) stay unbroken
        for i in range(6):
            obs_relax = _pinch_obs(100 + i * 30, 0.27, x=0.40, y=0.45)
            ev = engine.update(obs_relax)
            self.assertEqual([e.kind for e in ev], ["point"])
            self.assertTrue(engine.active)
            expected_x_relax = (0.80 * obs_relax.landmarks[8][0] + 0.20 * obs_relax.landmarks[4][0]) * BOARD_SIZE[0]
            self.assertAlmostEqual(engine.raw_cursor[0], expected_x_relax, delta=0.5)
        self.assertEqual(engine._sustained_open_frames, 0)

        # 6 consecutive frames at 0.30 (>= 0.29) hold for 5 frames and cut cleanly on the 6th frame
        for i in range(5):
            ev = engine.update(_pinch_obs(280 + i * 30, 0.30, x=0.40, y=0.45))
            self.assertEqual([e.kind for e in ev], ["point"])
            self.assertTrue(engine.active)
        end_ev = engine.update(_pinch_obs(430, 0.30, x=0.40, y=0.45))
        self.assertEqual([e.kind for e in end_ev], ["end"])
        self.assertTrue(end_ev[0].opening)
        self.assertFalse(engine.active)

    def test_bottom_edge_pinch_bridges_loss_and_single_finger_offscreen_vs_v_sign(self):
        aspect = BOARD_SIZE[0] / BOARD_SIZE[1]

        # 1) Pinch at y=0.88 with clipped wrist bridges 1-2 dropped frames without breaking active stroke
        def _low_pinch(ms: int, x: float, y: float, tip_gap: float, wrist_y: float = 0.96, palm_dy: float = 0.09):
            pts = [(x, y)] * 21
            pts[0] = (x, wrist_y)
            pts[9] = (x, wrist_y - palm_dy)
            pts[5] = (x - 0.06 / aspect, wrist_y - palm_dy)
            pts[17] = (x + 0.06 / aspect, wrist_y - palm_dy)
            pts[8] = (x, y)
            pts[4] = (x + tip_gap / aspect, y)
            return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))

        p_eng = GestureEngine(mirror=False)
        p_eng.update(_low_pinch(0, 0.45, 0.72, tip_gap=0.14, wrist_y=0.82, palm_dy=0.20))
        p_eng.update(_low_pinch(10, 0.45, 0.72, tip_gap=0.036, wrist_y=0.82, palm_dy=0.20))
        p_eng.update(_low_pinch(40, 0.45, 0.72, tip_gap=0.036, wrist_y=0.82, palm_dy=0.20))
        p_eng.update(_low_pinch(70, 0.46, 0.80, tip_gap=0.04, wrist_y=0.90, palm_dy=0.14))
        p_eng.update(_low_pinch(100, 0.47, 0.88, tip_gap=0.042, wrist_y=0.96, palm_dy=0.09))
        self.assertTrue(p_eng.active)
        # 2 missed frames at y=0.88 must bridge cleanly (y=0.88 < 0.975 real bottom exit)
        self.assertEqual(p_eng.update(HandObservation(130_000_000, BOARD_SIZE)), ())
        self.assertEqual(p_eng.update(HandObservation(160_000_000, BOARD_SIZE)), ())
        self.assertTrue(p_eng.active)
        res_ev = p_eng.update(_low_pinch(190, 0.48, 0.88, tip_gap=0.042, wrist_y=0.96, palm_dy=0.09))
        self.assertEqual([e.kind for e in res_ev], ["point"])
        self.assertTrue(p_eng.active)

        # 2) Single finger near bottom: off-screen middle/ring/pinky (tip_y >= 0.93) estimated straight
        # MUST still count as closed (only_index_start=True), while V-sign (middle tip_y=0.66) releases!
        x = 0.50
        pts = [(x, 0.96)] * 21
        pts[0] = (x, 1.02)
        # Index raised cleanly: MCP=0.90, PIP=0.82, TIP=0.72
        pts[5] = (x - 0.04 / aspect, 0.90)
        pts[6] = (x - 0.04 / aspect, 0.82)
        pts[8] = (x - 0.04 / aspect, 0.72)
        # Middle, ring, pinky off-screen at bottom (tip_y >= 0.94) even if estimated collinear/straight!
        for bx, mcp, pip, tip in ((0.00, 9, 10, 12), (0.05, 13, 14, 16), (0.10, 17, 18, 20)):
            mx = x + bx / aspect
            pts[mcp] = (mx, 0.95)
            pts[pip] = (mx, 0.96)
            pts[tip] = (mx, 0.98)
        # Thumb near bottom / relaxed
        pts[2] = (x - 0.07 / aspect, 0.96)
        pts[3] = (x - 0.09 / aspect, 0.95)
        pts[4] = (x - 0.08 / aspect, 0.94)

        posture_start = finger_posture(tuple(pts), aspect)
        self.assertIsNotNone(posture_start)
        self.assertTrue(posture_start.only_index_start)
        self.assertFalse(posture_start.release_now)

        # Now raise middle finger into a V-sign at the same bottom position (middle tip_y = 0.66)
        pts_v = list(pts)
        pts_v[9] = (x, 0.88)
        pts_v[10] = (x, 0.78)
        pts_v[12] = (x, 0.66)
        posture_v = finger_posture(tuple(pts_v), aspect)
        self.assertIsNotNone(posture_v)
        self.assertFalse(posture_v.only_index_start)
        self.assertTrue(posture_v.release_now)
        self.assertTrue(posture_v.clear_release)

    def test_is_open_palm_bottom_edge_false_and_bottom_reach_crop_mapping(self):
        from geoair.geometry import is_open_palm

        # 1) is_open_palm returns True even near bottom (wrist_y=0.88), while GestureEngine suppresses
        # palm eraser during an active stroke at wrist_y > 0.85 and triggers it only when inactive.
        def make_palm(wrist_y: float, dx: float = 0.0):
            pts = [(0.5 + dx, 0.5)] * 21
            pts[0] = (0.5 + dx, wrist_y)
            pts[9] = (0.5 + dx, wrist_y - 0.30)
            pts[5] = (0.42 + dx, wrist_y - 0.28)
            pts[17] = (0.58 + dx, wrist_y - 0.26)
            pts[3] = (0.38 + dx, wrist_y - 0.16)
            pts[4] = (0.28 + dx, wrist_y - 0.28)
            pts[6], pts[8] = (0.42 + dx, wrist_y - 0.44), (0.42 + dx, wrist_y - 0.60)
            pts[10], pts[12] = (0.50 + dx, wrist_y - 0.46), (0.50 + dx, wrist_y - 0.62)
            pts[14], pts[16] = (0.56 + dx, wrist_y - 0.44), (0.56 + dx, wrist_y - 0.58)
            pts[18], pts[20] = (0.62 + dx, wrist_y - 0.38), (0.64 + dx, wrist_y - 0.50)
            return tuple(pts)

        self.assertTrue(is_open_palm(make_palm(0.80), 16 / 9))
        self.assertTrue(is_open_palm(make_palm(0.88), 16 / 9))

        from geoair.gestures import PALM_ERASER_FRAMES

        palm_bottom = make_palm(0.88)
        palm_eng = GestureEngine(mirror=False, palm_eraser=True)
        palm_eng.update(_pinch_obs(0, 0.70, x=0.45, y=0.50))
        palm_eng.update(_pinch_obs(10, 0.18, x=0.45, y=0.50))
        palm_eng.update(_pinch_obs(40, 0.18, x=0.45, y=0.50))
        self.assertTrue(palm_eng.active)
        for i, dx in enumerate((0.0, 0.06, 0.0, 0.06, 0.0)):
            palm_eng.update(HandObservation((70 + i * 30) * 1_000_000, BOARD_SIZE, make_palm(0.88, dx=dx)))
        self.assertFalse(palm_eng.palm_erasing)

        idle_eng = GestureEngine(mirror=False, palm_eraser=True)
        for i, dx in enumerate((0.0, 0.06, 0.0, 0.03)):
            idle_eng.update(HandObservation((i + 1) * 30_000_000, BOARD_SIZE, make_palm(0.88, dx=dx)))
        self.assertTrue(idle_eng.palm_erasing)

        # 2) bottom_reach_crop=True maps x:0.05..0.95, y:0.00..0.90 1:1 onto BOARD_SIZE
        engine = GestureEngine(mirror=False, active_margin=0.0, bottom_reach_crop=True)
        for ms, nx, ny, exp_x, exp_y in (
            (10, 0.05, 0.00, 0.0, 0.0),
            (40, 0.50, 0.45, BOARD_SIZE[0] * 0.5, BOARD_SIZE[1] * 0.5),
            (70, 0.95, 0.90, float(BOARD_SIZE[0]), float(BOARD_SIZE[1])),
        ):
            engine.update(_pinch_obs(ms, 0.70, x=nx, y=ny))
            self.assertIsNotNone(engine.raw_cursor)
            self.assertAlmostEqual(engine.raw_cursor[0], exp_x, delta=0.5)
            self.assertAlmostEqual(engine.raw_cursor[1], exp_y, delta=0.5)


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

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            self.assertEqual(window.gesture.mode, "pinch")
            window.gesture_mode_select.setCurrentIndex(1)
            self.assertEqual(window.gesture.mode, "index")
            window.gesture_mode_select.setCurrentIndex(0)
            self.assertEqual(window.gesture.mode, "pinch")
        finally:
            window.close()

    def test_startup_validates_saved_preferences_per_field(self):
        from geoair.gestures import DEFAULT_PINCH_END, DEFAULT_PINCH_START
        from geoair.ui import MainWindow

        defaults = {
            "pinch_start": DEFAULT_PINCH_START,
            "pinch_end": DEFAULT_PINCH_END,
            "sensitivity": 1.0,
            "min_cutoff": 0.85,
            "beta": 0.030,
            "mirror": True,
            "gesture_mode": "pinch",
            "input_mode": "hybrid",
        }
        valid = {
            "pinch_start": 0.24,
            "pinch_end": 0.42,
            "sensitivity": 1.25,
            "min_cutoff": 3,
            "beta": 0.08,
            "mirror": False,
            "gesture_mode": "index",
            "input_mode": "pointer_only",
        }
        cases = (
            ("null pinch start", '{"pinch_start": null, "mirror": false}', {**defaults, "mirror": False}),
            ("malformed JSON", '{"pinch_start":', defaults),
            ("all preferences valid", json.dumps(valid), valid),
            (
                "wrong field types",
                '{"pinch_start": 0.24, "pinch_end": true, "sensitivity": "1.25", '
                '"min_cutoff": [], "beta": {}, "mirror": 0, "gesture_mode": [], '
                '"input_mode": "camera_only"}',
                {**defaults, "pinch_start": 0.24, "input_mode": "camera_only"},
            ),
            (
                "non-finite and overflowing numbers",
                '{"pinch_start": NaN, "pinch_end": 1e309, "sensitivity": -Infinity, '
                f'"min_cutoff": {10**400}, "beta": 0.08, "gesture_mode": "index"}}',
                {**defaults, "beta": 0.08, "gesture_mode": "index"},
            ),
        )
        for name, contents, expected in cases:
            with self.subTest(name=name), TemporaryDirectory() as directory:
                cfg = Path(directory) / "geoair_settings.json"
                cfg.write_text(contents, encoding="utf-8")
                window = MainWindow(auto_scan=False, settings_path=cfg)
                try:
                    window.show()
                    self.app.processEvents()
                    self.assertTrue(window.isVisible())
                    self.assertEqual(
                        {
                            "pinch_start": window.gesture.pinch_start,
                            "pinch_end": window.gesture.pinch_end,
                            "sensitivity": window.gesture.sensitivity,
                            "min_cutoff": window.gesture.filter.min_cutoff,
                            "beta": window.gesture.filter.beta,
                            "mirror": window.gesture.mirror,
                            "gesture_mode": window.gesture.mode,
                            "input_mode": window.input_mode,
                        },
                        expected,
                    )
                finally:
                    window.close()

    def test_persistent_separate_pinch_thresholds_and_live_ratio_readout(self):
        from geoair.ui import MainWindow

        with TemporaryDirectory() as directory:
            cfg = Path(directory) / "geoair_settings.json"
            w1 = MainWindow(auto_scan=False, settings_path=cfg)
            try:
                w1.pinch_start_spin.setValue(0.32)
                w1.pinch_end_spin.setValue(0.43)
                w1.z_weight_spin.setValue(0.0)
                self.assertEqual(w1.gesture.thresholds, (0.32, 0.43))
                self.assertAlmostEqual(w1.gesture.z_weight, 0.0, places=4)

                w1.pinch_start_spin.setValue(0.24)
                w1.pinch_end_spin.setValue(0.35)
                self.assertEqual(w1.gesture.thresholds, (0.24, 0.35))
                self.assertTrue(cfg.is_file())

                # Live ratio readout updates on pinch evaluation
                obs = _pinch_obs(100, 0.29)
                w1.gesture.update(obs)
                w1._update_live_ratio_label()
                self.assertIn("0.290", w1.live_ratio_label.text())
            finally:
                w1.close()

            # Reload in a fresh MainWindow -> persisted start & end must restore
            w2 = MainWindow(auto_scan=False, settings_path=cfg)
            try:
                self.assertAlmostEqual(w2.pinch_start_spin.value(), 0.24, places=2)
                self.assertAlmostEqual(w2.pinch_end_spin.value(), 0.35, places=2)
                self.assertAlmostEqual(w2.gesture.thresholds[0], 0.24, places=2)
                self.assertAlmostEqual(w2.gesture.thresholds[1], 0.35, places=2)
            finally:
                w2.close()

    def test_toolbar_dwell_does_not_complete_without_tracking_data(self):
        from geoair.camera import Camera
        from geoair.geometry import Fit
        from geoair.toolbar import DWELL_NS
        from geoair.ui import MainWindow

        class FakeMailbox:
            def __init__(self):
                self.items = []

            def publish(self, obs):
                self.items.append(obs)

            def drain(self):
                out = tuple(self.items)
                self.items.clear()
                return out, 0

        class FakeFrames:
            def peek(self):
                return None

        class FakePipeline:
            def __init__(self, camera, *_):
                self.camera = camera
                self.alive = True
                self.frames = FakeFrames()
                self.output = FakeMailbox()

            def start(self):
                self.alive = True

            def status(self):
                return None, None

            def shutdown(self):
                self.alive = False

            def join(self, _):
                return True

        window = MainWindow(pipeline_factory=FakePipeline, auto_scan=False, settings_path=None)
        try:
            window.set_layout_mode("odak")
            window.camera_select.addItem("Test", Camera(0, "DSHOW"))
            window._start_camera()
            btn = next(b for b in window.toolbar.dock_buttons if b.id == "dock:eraser")
            fit = Fit.inside(BOARD_SIZE, BOARD_SIZE)
            norm = fit.unproject(btn.rect.center, mirror=True)
            norm = (norm[0], norm[1] * (1.0 - window.gesture.bottom_margin))
            if getattr(window.gesture, 'bottom_reach_crop', False):
                norm = (0.05 + norm[0] * 0.90, norm[1] * 0.90)

            from time import perf_counter_ns

            # Frame 1: hand detected hovering over eraser button (timestamp >= window.accept_from)
            t0_ns = perf_counter_ns() + 100_000_000
            obs1 = _pinch_obs(t0_ns // 1_000_000, 0.7, x=norm[0], y=norm[1])
            window.session.output.publish(obs1)
            window._tick()
            self.assertEqual(window.toolbar.hovered_id, "dock:eraser")
            self.assertNotEqual(window.drawing.tool, "eraser")

            # Subsequent ticks with NO observations and wall clock past DWELL_NS + BRIEF_LOSS_NS
            with patch("geoair.ui.perf_counter_ns", return_value=window.last_observation_wall_ns + DWELL_NS + 200_000_000):
                window._tick()
            self.assertEqual(window.toolbar.dwell_progress, 0.0)
            self.assertNotEqual(window.drawing.tool, "eraser")

            # Also verify detected=False clears hover cleanly
            obs2 = _pinch_obs(t0_ns // 1_000_000 + 100, 0.7, x=norm[0], y=norm[1])
            window.session.output.publish(obs2)
            window._tick()
            self.assertEqual(window.toolbar.hovered_id, "dock:eraser")
            window.session.output.publish(HandObservation((t0_ns // 1_000_000 + 200) * 1_000_000, BOARD_SIZE))
            window._tick()
            self.assertIsNone(window.toolbar.hovered_id)
            self.assertEqual(window.toolbar.dwell_progress, 0.0)
            self.assertNotEqual(window.drawing.tool, "eraser")
        finally:
            window.close()

    def test_open_palm_and_palm_eraser_block_floating_ui_dwell_and_click_for_600ms(self):
        from time import perf_counter_ns
        from geoair.camera import Camera
        from geoair.geometry import Fit
        from geoair.toolbar import DWELL_NS
        from geoair.ui import MainWindow, PALM_UI_LOCK_NS

        class FakeMailbox:
            def __init__(self):
                self.items = []

            def publish(self, obs):
                self.items.append(obs)

            def drain(self):
                out = tuple(self.items)
                self.items.clear()
                return out, 0

        class FakeFrames:
            def peek(self):
                return None

        class FakePipeline:
            def __init__(self, camera, *_):
                self.camera = camera
                self.alive = True
                self.frames = FakeFrames()
                self.output = FakeMailbox()

            def start(self):
                self.alive = True

            def status(self):
                return None, None

            def shutdown(self):
                self.alive = False

            def join(self, _):
                return True

        def open_palm_over(ms: int, norm_xy: tuple[float, float]) -> HandObservation:
            cx, cy = norm_xy
            # Place landmark 8 & 9 near norm_xy with all 5 fingers clearly open (is_open_palm=True)
            pts = [(cx, cy)] * 21
            pts[0] = (cx, cy + 0.30)
            pts[5] = (max(0.05, cx - 0.04), cy + 0.12)
            pts[9] = (cx, cy + 0.10)  # palm = 0.20
            pts[13] = (min(0.95, cx + 0.03), cy + 0.12)
            pts[17] = (min(0.95, cx + 0.06), cy + 0.13)
            pts[2] = (max(0.04, cx - 0.06), cy + 0.22)
            pts[3] = (max(0.03, cx - 0.09), cy + 0.18)
            pts[4] = (max(0.02, cx - 0.12), cy + 0.12)
            pts[6], pts[7], pts[8] = (cx - 0.02, cy + 0.05), (cx - 0.01, cy + 0.02), (cx, cy)
            pts[10], pts[11], pts[12] = (cx + 0.01, cy + 0.04), (cx + 0.01, cy + 0.01), (cx + 0.01, cy - 0.02)
            pts[14], pts[15], pts[16] = (cx + 0.035, cy + 0.05), (cx + 0.035, cy + 0.02), (cx + 0.035, cy - 0.01)
            pts[18], pts[19], pts[20] = (cx + 0.06, cy + 0.07), (cx + 0.06, cy + 0.04), (cx + 0.06, cy + 0.01)
            return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))

        window = MainWindow(pipeline_factory=FakePipeline, auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            window._dismiss_onboarding_card()
            self.app.processEvents()
            window.camera_select.addItem("Test", Camera(0, "DSHOW"))
            window._start_camera()
            window.palm_eraser_check.setChecked(True)

            btn = window.ders_clear_btn
            clicks = []
            btn.clicked.connect(lambda: clicks.append(True))

            # Map floating header_clear_btn center into normalized camera coordinates
            btn_root_pt = btn.mapTo(window._root, btn.rect().center())
            board_pos = window.board.mapFrom(window._root, btn_root_pt)
            fit_in = Fit.inside(BOARD_SIZE, (max(1, window.board.width()), max(1, window.board.height())))
            bx = (float(board_pos.x()) - fit_in.x) * BOARD_SIZE[0] / max(1.0, fit_in.width)
            by = (float(board_pos.y()) - fit_in.y) * BOARD_SIZE[1] / max(1.0, fit_in.height)
            fit = Fit.cover(BOARD_SIZE, BOARD_SIZE)
            norm_btn = fit.unproject((bx, by), mirror=window.gesture.mirror)
            if getattr(window.gesture, 'bottom_reach_crop', False):
                norm_btn = (0.05 + norm_btn[0] * 0.90, norm_btn[1] * 0.90)

            base_ns = perf_counter_ns() + 100_000_000
            t_ms = base_ns // 1_000_000

            # 1) Five open fingers wiping over ders_clear_btn (even across > DWELL_NS) MUST block hover/dwell/click
            dwell_ms = DWELL_NS // 1_000_000
            wipe_dx = (0.0, 0.06, 0.0, -0.06, 0.0, 0.06, 0.0, 0.0)
            for idx, step_ms in enumerate((0, 100, 200, 300, 420, 540, 660, dwell_ms + 150)):
                cur_ns = (t_ms + step_ms) * 1_000_000
                wx = max(0.14, min(0.86, norm_btn[0] + wipe_dx[idx]))
                window.session.output.publish(open_palm_over(t_ms + step_ms, (wx, norm_btn[1])))
                with patch("geoair.ui.perf_counter_ns", return_value=cur_ns):
                    window._tick()
                self.assertEqual(window.board.air_dwell_progress, 0.0)
            self.assertTrue(window.gesture.palm_erasing)
            self.assertEqual(clicks, [])

            # 2) Close palm eraser by switching to closed/relaxed hand over the same button;
            # within 600 ms lockout window, dwell AND pinch begin over button MUST remain blocked!
            t_end_ms = t_ms + dwell_ms + 200
            for k in range(3):
                cur_ms = t_end_ms + k * 40
                cur_ns = cur_ms * 1_000_000
                window.session.output.publish(_pinch_obs(cur_ms, 0.65, x=norm_btn[0], y=max(0.02, norm_btn[1])))
                with patch("geoair.ui.perf_counter_ns", return_value=cur_ns):
                    window._tick()
            self.assertFalse(window.gesture.palm_erasing)

            # Hover + pinch begin inside 600 ms post-eraser lockout -> zero clicks
            for k in range(1, 5):
                cur_ms = t_end_ms + 80 + k * 100  # up to +480 ms < 600 ms
                self.assertLess(cur_ms * 1_000_000, window._palm_ui_lock_until_ns)
                ratio = 0.65 if k < 3 else 0.15
                window.session.output.publish(_pinch_obs(cur_ms, ratio, x=norm_btn[0], y=max(0.02, norm_btn[1])))
                with patch("geoair.ui.perf_counter_ns", return_value=cur_ms * 1_000_000):
                    window._tick()
                self.assertEqual(window.board.air_dwell_progress, 0.0)
            self.assertEqual(clicks, [])

            # After 600 ms lockout expires, normal dwell without open palm clicks once
            after_lock_ms = (window._palm_ui_lock_until_ns // 1_000_000) + 50
            for step_ms in (0, 150, 300, 450, dwell_ms + 30):
                cur_ms = after_lock_ms + step_ms
                window.session.output.publish(_pinch_obs(cur_ms, 0.65, x=norm_btn[0], y=max(0.02, norm_btn[1])))
                with patch("geoair.ui.perf_counter_ns", return_value=cur_ms * 1_000_000):
                    window._tick()
            self.assertEqual(len(clicks), 1)
            self.assertGreaterEqual(PALM_UI_LOCK_NS, 600_000_000)
        finally:
            window.close()

    def test_developer_debug_cursors_only_render_when_developer_mode_open(self):
        from PySide6.QtGui import QColor, QImage, QPainter
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.board.raw_cursor = (320.0, 260.0)
            window.board.cursor = (355.0, 260.0)

            def sample_pixels():
                img = QImage(*BOARD_SIZE, QImage.Format.Format_ARGB32_Premultiplied)
                img.fill(QColor("#111113"))
                painter = QPainter(img)
                try:
                    window.board._paint_indicators(painter)
                finally:
                    painter.end()
                return img.pixelColor(320, 260).name(), img.pixelColor(355, 260).name()

            # Developer mode closed by default -> zero debug cursor markers rendered
            self.assertFalse(window.board.show_debug_cursors)
            raw_closed, filt_closed = sample_pixels()
            self.assertNotEqual(raw_closed, QColor("#f59e0b").name())
            self.assertNotEqual(filt_closed, QColor("#22d3ee").name())

            # Developer mode open -> renders amber raw fingertip dot and cyan filtered dot
            window.developer_toggle.setChecked(True)
            self.assertTrue(window.board.show_debug_cursors)
            raw_open, filt_open = sample_pixels()
            self.assertEqual(raw_open, QColor("#f59e0b").name())
            self.assertEqual(filt_open, QColor("#22d3ee").name())

            # Closing developer mode again removes debug markers
            window.developer_toggle.setChecked(False)
            self.assertFalse(window.board.show_debug_cursors)
            raw_reclosed, filt_reclosed = sample_pixels()
            self.assertNotEqual(raw_reclosed, QColor("#f59e0b").name())
            self.assertNotEqual(filt_reclosed, QColor("#22d3ee").name())
        finally:
            window.close()

    def test_pinch_closeness_and_hover_ring_accent_feedback(self):
        from PySide6.QtGui import QColor, QImage, QPainter
        from geoair.drawing import StrokeEngine
        from geoair.raster import draw_cursor

        engine = GestureEngine(mirror=False)
        engine.update(_pinch_obs(0, 0.70))
        self.assertEqual(engine.pinch_closeness, 0.0)
        engine.update(_pinch_obs(33, 0.35))
        self.assertGreater(engine.pinch_closeness, 0.5)
        self.assertLess(engine.pinch_closeness, 1.0)
        engine.update(_pinch_obs(66, 0.25))
        self.assertEqual(engine.pinch_closeness, 1.0)

        # Hover ring shifts to accent color (#38bdf8) when closeness == 1.0 while center stays hollow
        drawing = StrokeEngine()
        drawing.width = 6
        img = QImage(80, 80, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor("#111113"))
        painter = QPainter(img)
        try:
            draw_cursor(painter, (40.0, 40.0), drawing, active=False, pinch_closeness=1.0)
        finally:
            painter.end()
        self.assertEqual(img.pixelColor(40, 40).name(), "#111113")
        ring_px = img.pixelColor(47, 40)
        self.assertGreater(ring_px.blue(), ring_px.red() + 60)

    def test_top_tools_bar_popovers_and_equation_panel_air_hit_while_header_stays_mouse_only(self):
        from PySide6.QtCore import QPoint, QRect
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            self.app.processEvents()

            def center_in_board(widget):
                root_pt = widget.mapTo(window._root, widget.rect().center())
                board_pos = window.board.mapFrom(window._root, root_pt)
                fit_in = Fit.inside(BOARD_SIZE, (max(1, window.board.width()), max(1, window.board.height())))
                bx = (float(board_pos.x()) - fit_in.x) * BOARD_SIZE[0] / max(1.0, fit_in.width)
                by = (float(board_pos.y()) - fit_in.y) * BOARD_SIZE[1] / max(1.0, fit_in.height)
                return (bx, by)

            # 1) top_tools_bar buttons respond to air-dwell
            for top_btn in (
                window.ders_env_btn,
                window.ders_guide_btn,
                window.ders_fx_btn,
                window.ders_image_btn,
                window.ders_save_btn,
            ):
                hit_btn, in_ui, _rpt = window._air_button_at_board_point(center_in_board(top_btn))
                self.assertIs(hit_btn, top_btn)
                self.assertTrue(in_ui)

            # 2) env_pop and guide_pop respond when open
            window._open_dock_popover("env")
            self.app.processEvents()
            env_choice = window._pop_env_buttons["chalkboard_green"]
            hit_env, in_env, _ = window._air_button_at_board_point(center_in_board(env_choice))
            self.assertIs(hit_env, env_choice)
            self.assertTrue(in_env)

            window._open_dock_popover("guide")
            self.app.processEvents()
            gd_choice = window._pop_guide_buttons["axes"]
            hit_gd, in_gd, _ = window._air_button_at_board_point(center_in_board(gd_choice))
            self.assertIs(hit_gd, gd_choice)
            self.assertTrue(in_gd)
            window._close_all_popovers()

            # 3) equation_panel sits below top_tools_bar (no Kaydet overlap) & its buttons are air-clickable
            window._toggle_equation_panel()
            self.app.processEvents()
            eq_top_root = window.equation_panel.mapTo(window._root, QPoint(0, 0)).y()
            tb_bottom_root = window.top_tools_bar.y() + window.top_tools_bar.height()
            self.assertGreaterEqual(eq_top_root, tb_bottom_root + 8)
            eq_root_rect = QRect(window.equation_panel.mapTo(window._root, QPoint(0, 0)), window.equation_panel.size())
            self.assertFalse(eq_root_rect.intersects(window.top_tools_bar.geometry()))

            for eq_btn in (
                window.equation_panel.plot_btn,
                window.equation_panel.axes_btn,
                window.equation_panel.keypad_toggle_btn,
            ):
                hit_eq, in_eq, _ = window._air_button_at_board_point(center_in_board(eq_btn))
                self.assertIs(hit_eq, eq_btn)
                self.assertTrue(in_eq)

            # 4) Mouse-only locked controls MUST remain blocked from air-dwell
            window.settings_toggle.setChecked(True)
            self.app.processEvents()
            for locked_btn in (
                window.header_clear_btn,
                window.fullscreen_fab,
                window.onboarding_start_btn,
                window.settings_toggle,
                window.advanced_toggle,
            ):
                hit_locked, in_locked, _ = window._air_button_at_board_point(center_in_board(locked_btn))
                self.assertIsNone(hit_locked)
                self.assertFalse(in_locked)

            # 5) Active stroke blocks ALL air UI hits
            window.drawing.handle(PenEvent("begin", 1_000_000, (400.0, 400.0), 0.2), 0.25)
            self.assertTrue(window.drawing.has_active)
            self.assertEqual(window._air_button_at_board_point(center_in_board(window.ders_fx_btn)), (None, False, None))
            self.assertEqual(
                window._air_button_at_board_point(center_in_board(window.equation_panel.plot_btn)),
                (None, False, None),
            )
            window.drawing.finish()
        finally:
            window.close()

    def test_palm_eraser_disabled_in_select_and_shape_modes_enabled_in_pen_and_eraser(self):
        from geoair.ui import MainWindow

        def _open_palm_obs(ms: int, x: float = 0.5, y: float = 0.5):
            return _pose_obs(
                ms,
                index_ext=True,
                middle_ext=True,
                ring_ext=True,
                pinky_ext=True,
                thumb_spread=0.95,
                thumb_ext=True,
                x=x,
                y=y,
            )

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.palm_eraser_check.setChecked(True)
            window._select_tool("pen")
            self.assertTrue(window.gesture.palm_eraser)

            window._select_tool("select")
            self.assertFalse(window.gesture.palm_eraser)
            # Feeding open-palm wipe frames in select mode must NOT trigger palm erasing
            wipe_xs = (0.45, 0.55, 0.45, 0.55, 0.45, 0.55)
            for idx, wx in enumerate(wipe_xs):
                events = window.gesture.update(_open_palm_obs(idx * 40, x=wx, y=0.5))
                self.assertFalse(any(ev.eraser for ev in events))
            self.assertFalse(window.gesture.palm_erasing)

            window._select_tool("shape")
            self.assertFalse(window.gesture.palm_eraser)
            for idx, wx in enumerate(wipe_xs, start=6):
                events = window.gesture.update(_open_palm_obs(idx * 40, x=wx, y=0.5))
                self.assertFalse(any(ev.eraser for ev in events))
            self.assertFalse(window.gesture.palm_erasing)

            window._select_tool("eraser")
            self.assertTrue(window.gesture.palm_eraser)

            window._select_tool("pen")
            self.assertTrue(window.gesture.palm_eraser)
        finally:
            window.close()

    def test_air_pinch_drag_updates_equation_panel_live_slider(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QSlider
        from geoair.ui import MainWindow

        class _StubQueue:
            def __init__(self):
                self.items = []

            def drain(self):
                out = list(self.items)
                self.items.clear()
                return out, 0

        class _StubFrames:
            def peek(self):
                return None

        class _StubSession:
            alive = True

            def __init__(self):
                self.output = _StubQueue()
                self.frames = _StubFrames()

            def status(self):
                return None, None

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            window._dismiss_onboarding_card()
            window._toggle_equation_panel()
            window._plot_equation("a*x^2 + b")
            self.app.processEvents()

            eq_sliders = [s for s in window.equation_panel.findChildren(QSlider) if s.isVisible()]
            self.assertTrue(eq_sliders, "Expected visible live parameter slider in equation_panel")
            target_slider = eq_sliders[0]
            self.assertIn(target_slider, window._air_slider_candidates())

            def slider_point_in_board(sl: QSlider, frac_x: float) -> tuple[float, float]:
                local_pt = QPoint(int(round(sl.width() * frac_x)), sl.height() // 2)
                root_pt = sl.mapTo(window._root, local_pt)
                board_pos = window.board.mapFrom(window._root, root_pt)
                fit_in = Fit.inside(BOARD_SIZE, (max(1, window.board.width()), max(1, window.board.height())))
                bx = (float(board_pos.x()) - fit_in.x) * BOARD_SIZE[0] / max(1.0, fit_in.width)
                by = (float(board_pos.y()) - fit_in.y) * BOARD_SIZE[1] / max(1.0, fit_in.height)
                return (bx, by)

            pt_left = slider_point_in_board(target_slider, 0.20)
            pt_right = slider_point_in_board(target_slider, 0.85)

            stub = _StubSession()
            window.session = stub
            window.accept_from = 0

            # 1) Air pinch "begin" grabs the live slider at ~20%
            obs1 = _pinch_obs(100, 0.20)
            with patch.object(
                window.gesture,
                "update",
                return_value=(PenEvent("begin", obs1.time_ns, pt_left, 0.20),),
            ):
                stub.output.items.append(obs1)
                window._tick()
            self.assertIs(window._air_drag_slider, target_slider)
            val_after_begin = target_slider.value()

            # 2) Air pinch "point" drags the live slider to ~85%
            obs2 = _pinch_obs(133, 0.20)
            with patch.object(
                window.gesture,
                "update",
                return_value=(PenEvent("point", obs2.time_ns, pt_right, 0.20),),
            ):
                stub.output.items.append(obs2)
                window._tick()
            self.assertIs(window._air_drag_slider, target_slider)
            self.assertGreater(target_slider.value(), val_after_begin)

            # 3) Air pinch "end" releases the slider drag cleanly
            obs3 = _pinch_obs(166, 0.60)
            with patch.object(
                window.gesture,
                "update",
                return_value=(PenEvent("end", obs3.time_ns, pt_right, 0.60, opening=True),),
            ):
                stub.output.items.append(obs3)
                window._tick()
            self.assertIsNone(window._air_drag_slider)
        finally:
            window.session = None
            window.close()

class ImprovedTrackingEngineTests(unittest.TestCase):
    def test_active_margin_maps_inner_camera_box_to_full_board(self):
        engine = GestureEngine(mirror=False, active_margin=0.10)
        obs_left = _pinch_obs(10, 0.70, x=0.10, y=0.10)
        engine.update(obs_left)
        self.assertIsNotNone(engine.raw_cursor)
        self.assertLessEqual(engine.raw_cursor[0], 1.0)
        self.assertLessEqual(engine.raw_cursor[1], 1.0)

        obs_right = _pinch_obs(40, 0.70, x=0.90, y=0.90)
        engine.update(obs_right)
        self.assertGreaterEqual(engine.raw_cursor[0], 1279.0)
        self.assertGreaterEqual(engine.raw_cursor[1], 719.0)

    def test_z_weight_zero_ignores_monocular_depth_noise(self):
        engine = GestureEngine(z_weight=0.0)
        engine.update(_pinch_obs(0, 0.70))
        noisy_z = tuple(0.35 if i == 4 else 0.0 for i in range(21))
        obs = HandObservation(40_000_000, (1280, 720), _pinch_obs(40, 0.20).landmarks, noisy_z)
        engine.update(obs)
        self.assertIsNotNone(engine.last_ratio)
        self.assertLess(engine.last_ratio, 0.25)

    def test_pinch_calibrator_computes_personalized_thresholds(self):
        from geoair.gestures import PinchCalibrator
        cal = PinchCalibrator(samples_per_stage=8, z_weight=0.20)
        self.assertEqual(cal.stage, "open")
        # 3 stability warm-up frames + 8 open samples
        for i in range(11):
            res = cal.feed(_pinch_obs(i * 30, 0.75))
            self.assertIsNone(res)
        self.assertEqual(cal.stage, "pinch")
        result = None
        # Wait past the 3-second transition delay, then 3 stability warm-up + 8 pinch samples
        for i in range(11):
            result = cal.feed(_pinch_obs(3500 + i * 30, 0.22))
        self.assertEqual(cal.stage, "done")
        self.assertIsNotNone(result)
        start, end = result
        self.assertGreaterEqual(start, 0.24)
        self.assertLessEqual(start, 0.30)
        self.assertGreaterEqual(end, 0.32)
        self.assertLessEqual(end, 0.38)
        self.assertGreaterEqual(end, start + 0.06)

    def test_pinch_calibrator_waits_for_transition_pause_and_stable_closed_pinch(self):
        from geoair.gestures import PinchCalibrator

        cal = PinchCalibrator(samples_per_stage=8, z_weight=0.20)
        # Moving ratios during open stage MUST NOT be collected (delta > 0.035)
        t_ms = 0
        for r in (0.80, 0.65, 0.55, 0.72, 0.50):
            cal.feed(_pinch_obs(t_ms, r))
            t_ms += 30
        self.assertEqual(len(cal.open_samples), 0)

        # Stationary open hand stabilizes after 3 frames and completes open stage
        for _ in range(11):
            cal.feed(_pinch_obs(t_ms, 0.76))
            t_ms += 30
        self.assertEqual(cal.stage, "pinch")
        self.assertGreater(cal.pinch_pause_remaining_s, 2.5)

        # Even closed-pinch frames during the 3-second transition pause MUST NOT be collected
        entered_ms = t_ms - 30
        while t_ms < entered_ms + 2900:
            cal.feed(_pinch_obs(t_ms, 0.18))
            t_ms += 250
        self.assertEqual(len(cal.pinch_samples), 0)

        # After the 3s pause: moving hand from open toward partial pinch (0.80 -> 0.65 -> 0.55)
        # or holding partial pinch (0.48) MUST NOT collect any samples
        t_ms = entered_ms + 3100
        for r in (0.80, 0.65, 0.55, 0.48, 0.48, 0.48, 0.48):
            cal.feed(_pinch_obs(t_ms, r))
            t_ms += 30
        self.assertEqual(len(cal.pinch_samples), 0)
        self.assertEqual(cal.stage, "pinch")

        # True full closed pinch moving 0.25 -> 0.21 -> 0.19 then holding steady ~0.18-0.21
        for r in (0.30, 0.24, 0.19):
            cal.feed(_pinch_obs(t_ms, r))
            t_ms += 30
        self.assertEqual(len(cal.pinch_samples), 0)

        result = None
        for idx in range(11):
            r = 0.19 if idx < 8 else 0.21
            result = cal.feed(_pinch_obs(t_ms, r))
            t_ms += 30
        self.assertEqual(cal.stage, "done")
        self.assertIsNotNone(result)
        start, end = result
        self.assertGreaterEqual(start, 0.24)
        self.assertLessEqual(start, 0.30)
        self.assertGreaterEqual(end, 0.32)
        self.assertLessEqual(end, 0.38)
        self.assertGreaterEqual(end, start + 0.06)

    def test_smoothing_presets_and_open_palm(self):
        from geoair.filtering import SMOOTHING_PRESETS
        from geoair.geometry import is_open_palm
        self.assertIn("balanced", SMOOTHING_PRESETS)
        pts = [(0.5, 0.5)] * 21
        pts[0] = (0.5, 0.80)
        pts[9] = (0.5, 0.50)
        pts[5] = (0.42, 0.52)
        pts[17] = (0.58, 0.54)
        pts[3] = (0.38, 0.64)
        pts[4] = (0.28, 0.52)
        pts[6], pts[8] = (0.42, 0.36), (0.42, 0.20)
        pts[10], pts[12] = (0.50, 0.34), (0.50, 0.18)
        pts[14], pts[16] = (0.56, 0.36), (0.56, 0.22)
        pts[18], pts[20] = (0.62, 0.42), (0.64, 0.30)
        self.assertTrue(is_open_palm(tuple(pts), 16 / 9))
    def test_open_palm_auto_eraser_triggers_and_restores(self):
        def make_open(ms: int, dx: float = 0.0, dy: float = 0.0) -> HandObservation:
            open_pts = [(0.5 + dx, 0.5 + dy)] * 21
            open_pts[0] = (0.5 + dx, 0.80 + dy)
            open_pts[9] = (0.5 + dx, 0.50 + dy)
            open_pts[5] = (0.42 + dx, 0.52 + dy)
            open_pts[17] = (0.58 + dx, 0.54 + dy)
            open_pts[3] = (0.38 + dx, 0.64 + dy)
            open_pts[4] = (0.28 + dx, 0.52 + dy)
            open_pts[6], open_pts[8] = (0.42 + dx, 0.36 + dy), (0.42 + dx, 0.20 + dy)
            open_pts[10], open_pts[12] = (0.50 + dx, 0.34 + dy), (0.50 + dx, 0.18 + dy)
            open_pts[14], open_pts[16] = (0.56 + dx, 0.36 + dy), (0.56 + dx, 0.22 + dy)
            open_pts[18], open_pts[20] = (0.62 + dx, 0.42 + dy), (0.64 + dx, 0.30 + dy)
            return HandObservation(ms * 1_000_000, (1280, 720), tuple(open_pts))

        engine = GestureEngine(palm_eraser=True)

        # Back-and-forth wipe triggers eraser begin, then continues emitting eraser point events
        events = []
        for i, dx in enumerate((-0.05, 0.05, -0.05, -0.02)):
            events.extend(engine.update(make_open(i * 30, dx=dx)))
        self.assertTrue(engine.palm_erasing)
        self.assertTrue(any(e.kind == "begin" and e.eraser for e in events))
        self.assertTrue(any(e.kind == "point" and e.eraser for e in events))

        # Closing fingers ends palm eraser after release frames
        end_events = []
        for i in range(3):
            end_events.extend(engine.update(_pinch_obs(200 + i * 30, 0.65)))
        self.assertFalse(engine.palm_erasing)
        self.assertTrue(any(e.kind == "end" and e.eraser for e in end_events))

    def test_palm_eraser_requires_back_and_forth_wipe_not_static_or_one_way(self):
        def make_open(ms: int, x: float = 0.50, y: float = 0.50) -> HandObservation:
            dx = x - 0.50
            dy = y - 0.50
            pts = [(0.5 + dx, 0.5 + dy)] * 21
            pts[0] = (0.5 + dx, 0.80 + dy)
            pts[9] = (0.5 + dx, 0.50 + dy)
            pts[5] = (0.42 + dx, 0.52 + dy)
            pts[17] = (0.58 + dx, 0.54 + dy)
            pts[3] = (0.38 + dx, 0.64 + dy)
            pts[4] = (0.28 + dx, 0.52 + dy)
            pts[6], pts[8] = (0.42 + dx, 0.36 + dy), (0.42 + dx, 0.20 + dy)
            pts[10], pts[12] = (0.50 + dx, 0.34 + dy), (0.50 + dx, 0.18 + dy)
            pts[14], pts[16] = (0.56 + dx, 0.36 + dy), (0.56 + dx, 0.22 + dy)
            pts[18], pts[20] = (0.62 + dx, 0.42 + dy), (0.64 + dx, 0.30 + dy)
            return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))

        # 1) Static open palm (10 frames) must NEVER trigger palm eraser
        engine = GestureEngine(mirror=False, palm_eraser=True)
        for i in range(10):
            evs = engine.update(make_open(i * 30, x=0.50, y=0.50))
            self.assertFalse(any(e.eraser for e in evs))
        self.assertFalse(engine.palm_erasing)

        # 2) One-way open palm slide (leaving space / carriage return: x 0.30 -> 0.70) must NEVER trigger
        engine2 = GestureEngine(mirror=False, palm_eraser=True)
        for i in range(9):
            x_val = 0.30 + i * 0.05
            evs = engine2.update(make_open(i * 30, x=x_val, y=0.50))
            self.assertFalse(any(e.eraser for e in evs))
        self.assertFalse(engine2.palm_erasing)

        # 3) Intentional back-and-forth wipe (x: 0.45 -> 0.56 -> 0.45) triggers palm eraser & closes on non-open hand
        engine3 = GestureEngine(mirror=False, palm_eraser=True)
        wipe_events = []
        for i, wx in enumerate((0.45, 0.56, 0.45, 0.48)):
            wipe_events.extend(engine3.update(make_open(i * 30, x=wx, y=0.50)))
        self.assertTrue(engine3.palm_erasing)
        self.assertTrue(any(e.kind == "begin" and e.eraser for e in wipe_events))
        self.assertTrue(any(e.kind == "point" and e.eraser for e in wipe_events))

        close_events = []
        for i in range(3):
            close_events.extend(engine3.update(_pinch_obs(200 + i * 30, 0.65)))
        self.assertFalse(engine3.palm_erasing)
        self.assertTrue(any(e.kind == "end" and e.eraser for e in close_events))

        # 4) Vertical back-and-forth wipe also triggers palm eraser
        engine4 = GestureEngine(mirror=False, palm_eraser=True)
        for i, wy in enumerate((0.45, 0.56, 0.45)):
            engine4.update(make_open(i * 30, x=0.50, y=wy))
        self.assertTrue(engine4.palm_erasing)

    def test_pinch_release_with_custom_thresholds_and_open_palm_never_sticks(self):
        def make_open_palm_obs(ms: int, dx: float = 0.0) -> HandObservation:
            pts = [(0.5 + dx, 0.5)] * 21
            pts[0] = (0.5 + dx, 0.80)
            pts[9] = (0.5 + dx, 0.50)
            pts[5] = (0.42 + dx, 0.52)
            pts[17] = (0.58 + dx, 0.54)
            pts[3] = (0.38 + dx, 0.64)
            pts[4] = (0.28 + dx, 0.52)
            pts[6], pts[8] = (0.42 + dx, 0.36), (0.42 + dx, 0.20)
            pts[10], pts[12] = (0.50 + dx, 0.34), (0.50 + dx, 0.18)
            pts[14], pts[16] = (0.56 + dx, 0.36), (0.56 + dx, 0.22)
            pts[18], pts[20] = (0.62 + dx, 0.42), (0.64 + dx, 0.30)
            return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))

        for palm_eraser_enabled in (False, True):
            with self.subTest(palm_eraser=palm_eraser_enabled):
                engine = GestureEngine(
                    mirror=False,
                    pinch_start=0.32,
                    pinch_end=0.43,
                    z_weight=0.0,
                    palm_eraser=palm_eraser_enabled,
                )
                self.assertEqual(engine.thresholds, (0.32, 0.43))

                # 1) Start stroke, then separate fingers to ratio=0.50 while moving -> MUST end within 2 frames
                engine.update(_pinch_obs(0, 0.70, x=0.30))
                engine.update(_pinch_obs(20, 0.22, x=0.30))
                engine.update(_pinch_obs(55, 0.22, x=0.31))
                self.assertTrue(engine.active)

                rel_events = []
                rel_events.extend(engine.update(_pinch_obs(90, 0.50, x=0.34)))
                rel_events.extend(engine.update(_pinch_obs(125, 0.495, x=0.37)))
                self.assertTrue(any(e.kind == "end" and not e.eraser for e in rel_events))
                self.assertFalse(engine.active)

                # 2) Start stroke again, then wide open ratio=0.75 -> MUST end on 1st frame
                engine.update(_pinch_obs(220, 0.65, x=0.40))
                engine.update(_pinch_obs(250, 0.20, x=0.40))
                engine.update(_pinch_obs(290, 0.20, x=0.41))
                self.assertTrue(engine.active)

                wide_events = engine.update(_pinch_obs(325, 0.75, x=0.43))
                self.assertEqual([e.kind for e in wide_events], ["end"])
                self.assertFalse(engine.active)

                # 3) Start stroke again, then open all 5 fingers (is_open_palm) -> MUST end on 1st frame
                # and never emit pen point events while hand stays open
                engine.update(_pinch_obs(420, 0.65, x=0.45))
                engine.update(_pinch_obs(450, 0.20, x=0.45))
                engine.update(_pinch_obs(490, 0.20, x=0.46))
                self.assertTrue(engine.active)

                open_ev_1 = engine.update(make_open_palm_obs(525, dx=0.0))
                self.assertTrue(any(e.kind == "end" and not e.eraser for e in open_ev_1))
                self.assertFalse(engine.active)
                for step_i in range(1, 4):
                    follow_ev = engine.update(make_open_palm_obs(525 + step_i * 33, dx=step_i * 0.02))
                    self.assertFalse(any(e.kind == "point" and not e.eraser for e in follow_ev))
                    self.assertFalse(engine.active)

    def test_slow_finger_separation_cuts_within_two_frames_using_tip_ratio_even_with_low_hold_distance(self):
        w, h = BOARD_SIZE
        aspect = w / h

        def slow_sep_obs(ms: int, tip_ratio_target: float, keep_low_hold: bool = True, x: float = 0.45):
            palm = 0.20
            pts = [(x, 0.6)] * 21
            pts[0] = (x, 0.70)
            pts[9] = (x, 0.50)  # palm = 0.20
            pts[5] = (x - 0.04 / aspect, 0.50)
            pts[6] = (x - 0.04 / aspect, 0.44)
            pts[8] = (x - 0.04 / aspect, 0.38)
            pts[7] = (x - 0.04 / aspect, 0.41)
            if keep_low_hold:
                # Thumb pulls down slightly toward DIP pad (7) while tips separate (4<->8 = tip_ratio_target * palm)
                tip_gap = tip_ratio_target * palm
                pts[4] = (x - 0.04 / aspect + (0.60 * tip_gap) / aspect, 0.38 + 0.80 * tip_gap)
            else:
                pts[4] = (x - 0.04 / aspect + (tip_ratio_target * palm) / aspect, 0.38)
            return HandObservation(ms * 1_000_000, BOARD_SIZE, tuple(pts))

        engine = GestureEngine(mirror=False)
        self.assertEqual(engine.thresholds, (0.25, 0.31))
        engine.update(slow_sep_obs(0, 0.70, keep_low_hold=False))
        engine.update(slow_sep_obs(10, 0.18, keep_low_hold=False))
        engine.update(slow_sep_obs(40, 0.18, keep_low_hold=False))
        self.assertTrue(engine.active)

        # Slowly separating: 0.25 -> 0.32 -> 0.35 -> 0.37 even while hold_distance stays low (< 0.34)
        engine.update(slow_sep_obs(65, 0.25, keep_low_hold=True))
        ev_32 = engine.update(slow_sep_obs(90, 0.29, keep_low_hold=True))
        self.assertEqual([e.kind for e in ev_32], ["point"])
        self.assertTrue(engine.active)

        release_evs = []
        release_evs.extend(engine.update(slow_sep_obs(150, 0.35, keep_low_hold=True)))
        release_evs.extend(engine.update(slow_sep_obs(210, 0.37, keep_low_hold=True)))
        self.assertEqual([e.kind for e in release_evs], ["end"])
        self.assertFalse(engine.active)

    def test_crisp_release_cuts_at_034_within_two_frames_and_sustained_open_cuts_on_fourth(self):
        engine = GestureEngine(mirror=False)
        self.assertEqual(engine.thresholds, (0.25, 0.31))
        for ms, ratio in ((0, 0.70), (10, 0.20), (40, 0.20)):
            engine.update(_pinch_obs(ms, ratio))
        self.assertTrue(engine.active)

        # Brief 2-frame bump at tip_ratio=0.30 (>= sustained_threshold=0.29, < end=0.31) then recovery to 0.22 stays active
        for ms in (70, 100):
            ev = engine.update(_pinch_obs(ms, 0.30))
            self.assertEqual([e.kind for e in ev], ["point"])
            self.assertTrue(engine.active)
        self.assertEqual(engine._sustained_open_frames, 2)
        ev_recover = engine.update(_pinch_obs(130, 0.22))
        self.assertEqual([e.kind for e in ev_recover], ["point"])
        self.assertTrue(engine.active)
        self.assertEqual(engine._sustained_open_frames, 0)

        # Crossing pinch_end (0.35 >= 0.31) cuts cleanly within at most 2 frames
        evs = []
        evs.extend(engine.update(_pinch_obs(160, 0.35)))
        evs.extend(engine.update(_pinch_obs(190, 0.35)))
        self.assertEqual([e.kind for e in evs], ["end"])
        self.assertTrue(evs[0].opening)
        self.assertFalse(engine.active)
        self.assertEqual(engine._sustained_open_frames, 0)

        # 6 consecutive frames at tip_ratio=0.30 trigger sustained-open PenEvent("end") on the 6th frame
        engine2 = GestureEngine(mirror=False)
        for ms, ratio in ((0, 0.70), (10, 0.20), (40, 0.20)):
            engine2.update(_pinch_obs(ms, ratio))
        self.assertTrue(engine2.active)
        for ms in (70, 100, 130, 160, 190):
            ev = engine2.update(_pinch_obs(ms, 0.30))
            self.assertEqual([e.kind for e in ev], ["point"])
            self.assertTrue(engine2.active)
        end_ev = engine2.update(_pinch_obs(220, 0.30))
        self.assertEqual([e.kind for e in end_ev], ["end"])
        self.assertTrue(end_ev[0].opening)
        self.assertFalse(engine2.active)
        self.assertEqual(engine2._sustained_open_frames, 0)

    def test_pinch_calibrator_caps_wide_open_hand_thresholds(self):
        from geoair.gestures import PinchCalibrator

        cal = PinchCalibrator(samples_per_stage=8, z_weight=0.0)
        # Open stage must reject ratios below 0.40
        t_ms = 0
        for _ in range(8):
            cal.feed(_pinch_obs(t_ms, 0.38))
            t_ms += 30
        self.assertEqual(len(cal.open_samples), 0)

        # Wide open palm (open_med = 0.72) followed by tight pinch (pinch_med = 0.09)
        for _ in range(11):
            cal.feed(_pinch_obs(t_ms, 0.72))
            t_ms += 30
        self.assertEqual(cal.stage, "pinch")

        t_ms += 3200
        result = None
        for _ in range(11):
            result = cal.feed(_pinch_obs(t_ms, 0.09))
            t_ms += 30
        self.assertEqual(cal.stage, "done")
        self.assertIsNotNone(result)
        start, end = result
        self.assertGreaterEqual(start, 0.24)
        self.assertLessEqual(start, 0.30)
        self.assertGreaterEqual(end, 0.32)
        self.assertLessEqual(end, 0.38)
        self.assertGreaterEqual(end, start + 0.06)

