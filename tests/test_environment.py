import unittest
import numpy as np

from geoair.environment import TwoHandZoomController, assess_environment
from geoair.observations import HandObservation


def _make_hand(cx: float, cy: float, palm_span: float = 0.16, pinch_ratio: float = 0.25):
    pts = [(cx, cy)] * 21
    # Wrist (0) and Middle MCP (9) define palm_span
    pts[0] = (cx, cy + palm_span * 0.5)
    pts[9] = (cx, cy - palm_span * 0.5)
    # Thumb tip (4) and Index tip (8) define pinch distance
    half_d = (palm_span * pinch_ratio) * 0.5
    pts[4] = (cx - half_d, cy)
    pts[8] = (cx + half_d, cy)
    return tuple(pts)


class EnvironmentAndTwoHandZoomTests(unittest.TestCase):
    def test_lighting_alerts(self):
        dark = np.full((120, 160, 3), 18, dtype=np.uint8)
        status = assess_environment(dark, None)
        self.assertEqual(status.level, "alert")
        self.assertEqual(status.code, "low_light")

        bright = np.full((120, 160, 3), 245, dtype=np.uint8)
        status_b = assess_environment(bright, None)
        self.assertEqual(status_b.level, "warn")
        self.assertEqual(status_b.code, "overexposed")

        normal = np.full((120, 160, 3), 120, dtype=np.uint8)
        status_ok = assess_environment(normal, None)
        self.assertEqual(status_ok.level, "ok")

    def test_hand_distance_warnings(self):
        normal = np.full((120, 160, 3), 120, dtype=np.uint8)
        obs_close = HandObservation(1, (1280, 720), _make_hand(0.5, 0.5, palm_span=0.45))
        self.assertEqual(assess_environment(normal, obs_close).code, "too_close")

        obs_far = HandObservation(2, (1280, 720), _make_hand(0.5, 0.5, palm_span=0.04))
        self.assertEqual(assess_environment(normal, obs_far).code, "too_far")

        obs_ok = HandObservation(3, (1280, 720), _make_hand(0.5, 0.5, palm_span=0.18))
        self.assertEqual(assess_environment(normal, obs_ok).level, "ok")

    def test_two_hand_pinch_to_zoom_in_and_out(self):
        ctrl = TwoHandZoomController()
        # Single hand should not activate
        single = HandObservation(1, (1280, 720), _make_hand(0.4, 0.5, pinch_ratio=0.2))
        active, scale = ctrl.update(single, 1.0)
        self.assertFalse(active)
        self.assertIsNone(scale)

        # Two hands pinched at distance 0.20 (2 frames to lock anchor)
        obs1 = HandObservation(
            2, (1280, 720),
            _make_hand(0.40, 0.5, pinch_ratio=0.22),
            (),
            _make_hand(0.60, 0.5, pinch_ratio=0.22),
        )
        a1, _ = ctrl.update(obs1, 1.0)
        self.assertFalse(a1)
        a2, _ = ctrl.update(obs1, 1.0)
        self.assertTrue(a2)

        # Spread hands apart to 0.36 -> zoom in
        obs_spread = HandObservation(
            3, (1280, 720),
            _make_hand(0.32, 0.5, pinch_ratio=0.22),
            (),
            _make_hand(0.68, 0.5, pinch_ratio=0.22),
        )
        a3, s3 = ctrl.update(obs_spread, 1.0)
        self.assertTrue(a3)
        self.assertIsNotNone(s3)
        self.assertGreater(s3, 1.0)

        # Move hands closer to 0.10 -> zoom out
        obs_close = HandObservation(
            4, (1280, 720),
            _make_hand(0.45, 0.5, pinch_ratio=0.22),
            (),
            _make_hand(0.55, 0.5, pinch_ratio=0.22),
        )
        cur = s3
        for _ in range(4):
            a4, s4 = ctrl.update(obs_close, cur)
            if s4 is not None:
                cur = s4
        self.assertTrue(a4)
        self.assertLess(cur, 1.0)

        # Release one hand -> cleanly exits zoom mode
        obs_rel = HandObservation(
            5, (1280, 720),
            _make_hand(0.45, 0.5, pinch_ratio=0.90),
            (),
            _make_hand(0.55, 0.5, pinch_ratio=0.22),
        )
        a5, s5 = ctrl.update(obs_rel, cur)
        self.assertFalse(a5)
        self.assertIsNone(s5)


if __name__ == "__main__":
    unittest.main()
