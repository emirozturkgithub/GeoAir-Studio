from importlib.util import find_spec
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from geoair.config import BOARD_SIZE
from geoair.drawing import StrokeEngine
from geoair.geometry import is_fist, is_open_palm, is_relaxed_closed_palm
from geoair.gestures import (
    DOUBLE_OPEN_CLEAR_COOLDOWN_NS,
    DOUBLE_OPEN_CLEAR_WINDOW_NS,
    GestureEngine,
)
from geoair.observations import HandObservation
from geoair.settings import DEFAULT_DOUBLE_OPEN_CLEAR, sanitize_double_open_clear


def _make_open_palm(wrist_y: float = 0.72):
    pts = [(0.5, 0.5)] * 21
    pts[0] = (0.50, wrist_y)
    pts[9] = (0.50, wrist_y - 0.30)
    pts[5] = (0.42, wrist_y - 0.28)
    pts[17] = (0.58, wrist_y - 0.26)
    pts[3] = (0.38, wrist_y - 0.16)
    pts[4] = (0.28, wrist_y - 0.28)
    pts[6], pts[8] = (0.42, wrist_y - 0.44), (0.42, wrist_y - 0.60)
    pts[10], pts[12] = (0.50, wrist_y - 0.46), (0.50, wrist_y - 0.62)
    pts[14], pts[16] = (0.56, wrist_y - 0.44), (0.56, wrist_y - 0.58)
    pts[18], pts[20] = (0.62, wrist_y - 0.38), (0.64, wrist_y - 0.50)
    return tuple(pts)


def _make_fist(wrist_y: float = 0.72):
    pts = [(0.5, 0.5)] * 21
    pts[0] = (0.50, wrist_y)
    pts[9] = (0.50, wrist_y - 0.30)
    pts[5] = (0.43, wrist_y - 0.28)
    pts[13] = (0.55, wrist_y - 0.28)
    pts[17] = (0.60, wrist_y - 0.26)
    pts[3] = (0.42, wrist_y - 0.16)
    pts[4] = (0.46, wrist_y - 0.20)
    pts[6], pts[8] = (0.43, wrist_y - 0.38), (0.44, wrist_y - 0.22)
    pts[10], pts[12] = (0.50, wrist_y - 0.40), (0.50, wrist_y - 0.22)
    pts[14], pts[16] = (0.55, wrist_y - 0.38), (0.54, wrist_y - 0.22)
    pts[18], pts[20] = (0.60, wrist_y - 0.34), (0.58, wrist_y - 0.20)
    return tuple(pts)


def _make_relaxed_closed(wrist_y: float = 0.72):
    """Natural relaxed closed hand: 3 fingers loosely curled, 1 finger (index) slightly extended."""
    pts = list(_make_fist(wrist_y))
    # Index loosely extended (ext > 1.15), so strict is_fist is False while is_relaxed_closed_palm is True
    pts[6], pts[8] = (0.42, wrist_y - 0.40), (0.42, wrist_y - 0.52)
    # Other 3 fingers loosely closed (ext ~ 0.96, not tightly clenched)
    pts[10], pts[12] = (0.50, wrist_y - 0.36), (0.50, wrist_y - 0.34)
    pts[14], pts[16] = (0.55, wrist_y - 0.35), (0.55, wrist_y - 0.33)
    pts[18], pts[20] = (0.60, wrist_y - 0.32), (0.59, wrist_y - 0.30)
    return tuple(pts)


def _feed_sequence(
    engine: GestureEngine,
    poses: list[tuple[str, int]],
    start_ns: int = 100_000_000,
    step_ns: int = 33_000_000,
):
    pose_map = {
        "open": _make_open_palm(),
        "fist": _make_fist(),
        "relaxed": _make_relaxed_closed(),
    }
    t = start_ns
    triggered = False
    for kind, count in poses:
        lm = pose_map[kind]
        for _ in range(count):
            engine.update(HandObservation(t, BOARD_SIZE, lm))
            if engine.consume_clear_board_gesture():
                triggered = True
            t += step_ns
    return triggered, t


class DoubleOpenClearTests(unittest.TestCase):
    def test_default_eraser_radius_and_settings(self):
        self.assertEqual(StrokeEngine().eraser_radius, 25)
        self.assertEqual(DOUBLE_OPEN_CLEAR_WINDOW_NS, 3_200_000_000)
        self.assertTrue(GestureEngine().double_open_clear)
        self.assertTrue(DEFAULT_DOUBLE_OPEN_CLEAR)
        self.assertTrue(sanitize_double_open_clear(None))
        self.assertTrue(sanitize_double_open_clear("yes"))
        self.assertFalse(sanitize_double_open_clear(False))
        self.assertTrue(sanitize_double_open_clear(True))

    def test_synthetic_poses_are_valid(self):
        aspect = BOARD_SIZE[0] / BOARD_SIZE[1]
        self.assertTrue(is_open_palm(_make_open_palm(), aspect))
        self.assertFalse(is_fist(_make_open_palm(), aspect))
        self.assertFalse(is_relaxed_closed_palm(_make_open_palm(), aspect))
        self.assertTrue(is_fist(_make_fist(), aspect))
        self.assertTrue(is_relaxed_closed_palm(_make_fist(), aspect))
        self.assertFalse(is_fist(_make_relaxed_closed(), aspect))
        self.assertTrue(is_relaxed_closed_palm(_make_relaxed_closed(), aspect))

    def test_double_open_close_triggers_once_and_respects_cooldown(self):
        engine = GestureEngine(mirror=False, palm_eraser=True, double_open_clear=True)
        seq = [("open", 2), ("fist", 2), ("open", 2), ("fist", 2), ("open", 2)]
        triggered, t_end = _feed_sequence(engine, seq, start_ns=100_000_000, step_ns=33_000_000)
        self.assertTrue(triggered)
        self.assertFalse(engine.consume_clear_board_gesture())
        self.assertFalse(engine.palm_erasing)

        # Immediate second attempt inside 2.0s cooldown must NOT trigger
        triggered_cooldown, _ = _feed_sequence(engine, seq, start_ns=t_end + 50_000_000, step_ns=33_000_000)
        self.assertFalse(triggered_cooldown)

        # After 2.0s cooldown has elapsed, it triggers cleanly again
        after_cd = t_end + DOUBLE_OPEN_CLEAR_COOLDOWN_NS + 50_000_000
        triggered_again, _ = _feed_sequence(engine, seq, start_ns=after_cd, step_ns=33_000_000)
        self.assertTrue(triggered_again)

    def test_relaxed_closed_palm_single_frame_triggers_within_2_6s(self):
        engine = GestureEngine(mirror=False, palm_eraser=True, double_open_clear=True)
        # 1-frame relaxed closed palm and ~2.2s total duration (within 2.6s window)
        seq = [("open", 2), ("relaxed", 1), ("open", 20), ("relaxed", 20), ("open", 2)]
        triggered, _ = _feed_sequence(engine, seq, start_ns=100_000_000, step_ns=50_000_000)
        self.assertTrue(triggered)

    def test_single_cycle_does_not_trigger(self):
        engine = GestureEngine(mirror=False, palm_eraser=True, double_open_clear=True)
        triggered, _ = _feed_sequence(
            engine,
            [("open", 2), ("relaxed", 2), ("open", 3)],
            start_ns=100_000_000,
            step_ns=33_000_000,
        )
        self.assertFalse(triggered)

    def test_slow_sequence_exceeding_3_2s_window_does_not_trigger(self):
        engine = GestureEngine(mirror=False, palm_eraser=True, double_open_clear=True)
        # Cycle 1 completes at ~0.2s; wait 3.5s (> 3.2s window) before Cycle 2 completes
        step_ns = 50_000_000
        triggered_1, t1 = _feed_sequence(
            engine,
            [("open", 2), ("fist", 2), ("open", 2)],
            start_ns=100_000_000,
            step_ns=step_ns,
        )
        self.assertFalse(triggered_1)
        triggered_2, _ = _feed_sequence(
            engine,
            [("fist", 2), ("open", 2)],
            start_ns=t1 + 3_500_000_000,
            step_ns=step_ns,
        )
        self.assertFalse(triggered_2)

    def test_4s_open_palm_eraser_then_double_open_close_with_blur_gap_triggers(self):
        engine = GestureEngine(mirror=False, palm_eraser=True, double_open_clear=True)
        open_lm = _make_open_palm()
        relaxed_lm = _make_relaxed_closed()
        t = 100_000_000
        step_ns = 50_000_000

        # 1) Wipe open palm then hold for 4.0s (80 * 50ms) -> orange palm eraser becomes active
        open_right = tuple((x + 0.07, y) for x, y in open_lm)
        for idx in range(80):
            lm = open_right if idx in (1, 2) else open_lm
            engine.update(HandObservation(t, BOARD_SIZE, lm))
            self.assertFalse(engine.consume_clear_board_gesture())
            t += step_ns
        self.assertTrue(engine.palm_erasing)

        # 2) Within 3.0s, perform 2 close-open cycles including a 2-frame motion-blur loss
        engine.update(HandObservation(t, BOARD_SIZE, relaxed_lm))
        t += step_ns
        engine.update(HandObservation(t, BOARD_SIZE, ()))  # 1-frame motion blur dropout
        t += step_ns
        engine.update(HandObservation(t, BOARD_SIZE, open_lm))
        t += step_ns
        self.assertFalse(engine.consume_clear_board_gesture())

        engine.update(HandObservation(t, BOARD_SIZE, relaxed_lm))
        t += step_ns
        engine.update(HandObservation(t, BOARD_SIZE, ()))  # 1-frame motion blur dropout
        t += step_ns
        engine.update(HandObservation(t, BOARD_SIZE, open_lm))
        self.assertTrue(engine.consume_clear_board_gesture())
        self.assertFalse(engine.palm_erasing)

    def test_disabled_setting_never_triggers(self):
        engine = GestureEngine(mirror=False, palm_eraser=True, double_open_clear=False)
        seq = [("open", 2), ("fist", 2), ("open", 2), ("fist", 2), ("open", 2)]
        triggered, _ = _feed_sequence(engine, seq, start_ns=100_000_000, step_ns=33_000_000)
        self.assertFalse(triggered)


@unittest.skipUnless(find_spec("PySide6"), "PySide6-Essentials kurulu değil.")
class ClearConfirmCapsuleQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_clear_confirm_card_cancel_timeout_esc_and_confirm(self):
        from geoair.gestures import PenEvent
        from geoair.ui import MainWindow

        window = MainWindow(auto_scan=False, settings_path=None)
        try:
            window.resize(1280, 760)
            window.show()
            window._dismiss_onboarding_card()
            self.app.processEvents()

            # Draw one stroke on the board
            window.drawing.handle(PenEvent("begin", 1_000_000, (200.0, 200.0), 0.2), 0.25)
            window.drawing.handle(PenEvent("point", 2_000_000, (320.0, 260.0), 0.2), 0.25)
            window.drawing.handle(PenEvent("end", 3_000_000), 0.25)
            self.assertEqual(len(window.drawing.strokes), 1)

            # Triggering confirmation card does NOT immediately erase strokes
            window._show_clear_confirm_card()
            self.app.processEvents()
            self.assertTrue(window.clear_confirm_card.isVisible())
            self.assertEqual(len(window.drawing.strokes), 1)

            # Re-triggering while visible keeps single card cleanly
            window._show_clear_confirm_card()
            self.assertTrue(window.clear_confirm_card.isVisible())

            # Clicking Cancel closes card without erasing
            window.clear_confirm_cancel_btn.click()
            self.app.processEvents()
            self.assertFalse(window.clear_confirm_card.isVisible())
            self.assertEqual(len(window.drawing.strokes), 1)

            # Pressing Esc (_exit_fullscreen) closes card without erasing
            window._show_clear_confirm_card()
            self.app.processEvents()
            window._exit_fullscreen()
            self.app.processEvents()
            self.assertFalse(window.clear_confirm_card.isVisible())
            self.assertEqual(len(window.drawing.strokes), 1)

            # Clicking Confirm clears the board and closes the card
            window._show_clear_confirm_card()
            self.app.processEvents()
            window.clear_confirm_ok_btn.click()
            self.app.processEvents()
            self.assertFalse(window.clear_confirm_card.isVisible())
            self.assertEqual(len(window.drawing.strokes), 0)
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
