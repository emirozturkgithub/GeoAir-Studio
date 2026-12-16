import ast
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from geoair.camera import Camera, CameraEngine, CameraFormat, list_cameras
from geoair.config import BOARD_SIZE
from geoair.drawing import StrokeEngine, shape_segments
from geoair.filtering import OneEuroFilter
from geoair.geometry import Fit, pinch_ratio
from geoair.gestures import GestureEngine, PenEvent
from geoair.mailbox import LatestFrame, Observations
from geoair.observations import HandObservation
from geoair.pipeline import CameraPipeline
from geoair.profiles import PROFILES
from geoair.telemetry import Telemetry, latency
from geoair.toolbar import AirToolbar, DWELL_NS
from geoair.tracking import HandTrackingEngine, VideoTimestamps, require_model

ROOT = Path(__file__).resolve().parents[1]


def hand(ms, ratio, size=BOARD_SIZE, x=0.5):
    width, height = size
    points = [(x, 0.4)] * 21
    points[0], points[9] = (x, 0.7), (x, 0.5)
    points[4] = (x + ratio * 0.2 * height / width, 0.4)
    return HandObservation(ms * 1_000_000, size, tuple(points))


def point(kind, ms, x, y=100, ratio=0.18):
    return PenEvent(kind, ms * 1_000_000, (x, y), ratio)


class GestureTests(unittest.TestCase):
    def test_aspect_and_invalid_measurements(self):
        for size in ((640, 480), (1280, 720), (1920, 1080)):
            obs = hand(0, 0.37, size)
            self.assertAlmostEqual(pinch_ratio(obs.landmarks, size[0] / size[1]), 0.37)
        self.assertIsNone(pinch_ratio(((0, 0),) * 21, 1))
        bad = list(hand(0, 0.3).landmarks)
        bad[8] = (math.nan, 0.4)
        self.assertIsNone(pinch_ratio(tuple(bad), 1))
        self.assertIsNone(pinch_ratio((), 1))

    def test_letterbox_and_mirror_round_trip(self):
        fit = Fit.inside((640, 480), BOARD_SIZE)
        self.assertEqual((fit.x, fit.y, fit.width, fit.height), (160, 0, 960, 720))
        self.assertEqual(fit.project((0, 0), True), (1120, 0))
        view = Fit.inside(BOARD_SIZE, (640, 640))
        self.assertAlmostEqual(view.unproject(view.project((0.5, 0.33)))[1], 0.33)

    def test_one_euro_elapsed_time_and_reset(self):
        first, second = OneEuroFilter(beta=0), OneEuroFilter(beta=0)
        for filter_ in (first, second):
            filter_.update((0, 0), 0)
        fast = first.update((10, 10), 16_000_000)
        self.assertGreater(second.update((10, 10), 40_000_000)[0], fast[0])
        self.assertEqual(first.update((200, 200), 16_000_000), fast)
        first.reset()
        self.assertEqual(first.update((200, 200), 17_000_000), (200, 200))

    def test_hysteresis_uses_time_and_preserves_medium_pinch(self):
        engine = GestureEngine()
        for ms, ratio in ((0, 0.6), (5, 0.2), (6, 0.2), (7, 0.2), (18, 0.34), (40, 0.19)):
            self.assertFalse(engine.update(hand(ms, ratio)))
        self.assertEqual([e.kind for e in engine.update(hand(68, 0.19))], ["begin", "point"])
        # Brief 1-3 frame medium pinch inside hysteresis band (start < 0.31 < end) preserves stroke
        for ms in (75, 82, 89):
            self.assertEqual(engine.update(hand(ms, 0.31))[0].kind, "point")
        # Clearly open hand (>= end + release margin) cuts immediately
        end_events = engine.update(hand(96, 0.52))
        self.assertEqual([e.kind for e in end_events], ["end"])
        self.assertTrue(end_events[0].opening)
        self.assertFalse(engine.active)

    def test_loss_finishes_and_rearms_only_after_open(self):
        engine, strokes = GestureEngine(), StrokeEngine()

        def update(observation):
            events = engine.update(observation)
            for event in events:
                strokes.handle(event, engine.thresholds[0])
            return events

        for ms, ratio in ((0, 0.8), (10, 0.18), (44, 0.18)):
            update(hand(ms, ratio))
        self.assertTrue(strokes.active)
        self.assertEqual(update(HandObservation(190_000_000, BOARD_SIZE))[0].kind, "end")
        self.assertIsNone(engine.filter.time_ns)
        self.assertEqual(len(strokes.strokes), 1)
        self.assertFalse(update(hand(211, 0.18)))
        self.assertFalse(update(hand(245, 0.18)))
        update(hand(270, 0.7))
        update(hand(305, 0.18, x=0.2))
        self.assertEqual(update(hand(332, 0.18, x=0.2))[0].kind, "begin")
        self.assertNotEqual(strokes.active.uid, strokes.strokes[0].uid)
        self.assertEqual(update(hand(650, 0.18))[0].kind, "end")
        self.assertIsNone(strokes.active)

    def test_model_timestamps_monotonic_and_reset_by_session(self):
        clock = VideoTimestamps()
        self.assertEqual([clock.next(t) for t in (9_000_000, 9_000_001, 8_000_000, 30_000_000)],
                         [0, 1, 2, 21])
        self.assertEqual(VideoTimestamps().next(50_000_000), 0)

    def test_lite_4_3_camera_cursor_reaches_full_board_edges(self):
        lite_size = (640, 480)
        engine_left = GestureEngine(mirror=False)
        engine_left.update(hand(0, 0.7, size=lite_size, x=0.0))
        self.assertAlmostEqual(engine_left.cursor[0], 0.0, places=3)

        engine_right = GestureEngine(mirror=False)
        engine_right.update(hand(0, 0.7, size=lite_size, x=1.0))
        self.assertAlmostEqual(engine_right.cursor[0], float(BOARD_SIZE[0]), places=3)


class DrawingTests(unittest.TestCase):
    def test_roi_detects_diagonal_crossing_away_from_endpoints_and_midpoint(self):
        drawing = StrokeEngine()
        drawing.handle(point("begin", 0, 0, 0), 0.28)
        drawing.handle(point("point", 1, 100, 100), 0.28)
        drawing.finish()
        self.assertEqual(drawing.classify_roi((18, 18, 23, 23)), "handwriting")
        self.assertEqual(drawing.classify_roi((23, 23, 18, 18)), "handwriting")

    def test_roi_accounts_for_width_without_counting_a_near_miss(self):
        drawing = StrokeEngine()
        drawing.width = 5
        drawing.handle(point("begin", 0, 0, 0), 0.28)
        drawing.handle(point("point", 1, 100, 100), 0.28)
        drawing.finish()
        self.assertEqual(drawing.classify_roi((18, 26, 23, 31)), "handwriting")
        self.assertEqual(drawing.classify_roi((18, 27, 23, 32)), "empty")

    def test_roi_detects_a_single_point_and_its_round_edge(self):
        drawing = StrokeEngine()
        drawing.width = 5
        drawing.handle(point("begin", 0, 10, 10), 0.28)
        drawing.finish()
        self.assertEqual(drawing.classify_roi((9, 9, 11, 11)), "handwriting")
        self.assertEqual(drawing.classify_roi((12, 9, 15, 11)), "handwriting")
        self.assertEqual(drawing.classify_roi((12, 12, 15, 15)), "empty")

    def test_roi_classifies_only_drawn_shape_edges(self):
        drawing = StrokeEngine()
        drawing.tool = "shape"
        drawing.shape = "rect"
        drawing.handle(point("begin", 0, 0, 0), 0.28)
        drawing.handle(point("point", 1, 100, 100), 0.28)
        drawing.finish()
        self.assertEqual(drawing.classify_roi((18, -1, 23, 1)), "handwriting")
        self.assertEqual(drawing.classify_roi((18, 18, 23, 23)), "empty")

    def test_roi_prefers_handwriting_over_a_graph_in_the_same_area(self):
        drawing = StrokeEngine()
        roi = (18, 18, 23, 23)
        drawing.add_graph_strokes([[(0, 0), (100, 100)]])
        drawing.handle(point("begin", 0, 10, 50), 0.28)
        drawing.handle(point("point", 1, 90, 50), 0.28)
        drawing.finish()
        self.assertEqual(drawing.classify_roi(roi), "graph_only")
        drawing.handle(point("begin", 2, 10, 21), 0.28)
        drawing.handle(point("point", 3, 90, 21), 0.28)
        drawing.finish()
        self.assertEqual(drawing.classify_roi(roi), "handwriting")

    def test_tail_rejects_small_opening_hook_only(self):
        for last_ratio, expected in ((0.36, 3), (0.20, 4)):
            drawing = StrokeEngine()
            for event in (point("begin", 0, 100), point("point", 23, 115),
                          point("point", 54, 125), point("point", 75, 121, ratio=last_ratio)):
                drawing.handle(event, 0.28)
            drawing.handle(PenEvent("end", 105_000_000, opening=True), 0.28)
            stroke = drawing.strokes[0]
            self.assertEqual(len(stroke.samples), expected)
            self.assertEqual(stroke.bounds, (97.5, 97.5, 127.5, 102.5))

    def test_stroke_and_tail_are_bounded(self):
        drawing = StrokeEngine()
        drawing.handle(point("begin", 0, 0), 0.28)
        for i in range(1, 4097):
            drawing.handle(point("point", i, i * 2), 0.28)
            if drawing.active:
                self.assertLessEqual(len(drawing.active.tail), 6)
        self.assertIsNone(drawing.active)
        self.assertEqual(drawing.point_count, 4096)

    def test_active_stroke_min_step_and_corner_preserving_smoothing(self):
        from geoair.drawing import ActiveStroke, Sample

        # 1) Minimum step 1.8 px filters micro-jitter while keeping deliberate motion
        active = ActiveStroke(uid=1, color="#ffffff", width=5)
        active.append(Sample((100.0, 100.0), 0))
        active.append(Sample((101.0, 100.5), 10_000_000))  # ~1.12 px < 1.8 -> ignored
        active.append(Sample((102.5, 100.0), 20_000_000))  # 2.5 px >= 1.8 -> kept
        self.assertEqual(len(active.stable) + len(active.tail), 2)

        # 2) Single-pass smoothing reduces interior jitter while keeping exact endpoints
        jitter_pts = [
            (100.0, 200.0),
            (112.0, 204.0),
            (124.0, 196.0),
            (136.0, 204.0),
            (148.0, 196.0),
            (160.0, 200.0),
        ]
        s_jitter = ActiveStroke(uid=2, color="#ffffff", width=5)
        for idx, pt in enumerate(jitter_pts):
            s_jitter.append(Sample(pt, idx * 20_000_000, 0.18))
        out_j = s_jitter.finalized(opening=False, start_ratio=0.25)
        self.assertEqual(out_j[0].point, jitter_pts[0])
        self.assertEqual(out_j[-1].point, jitter_pts[-1])
        raw_dev = max(abs(p[1] - 200.0) for p in jitter_pts[1:-1])
        smooth_dev = max(abs(s.point[1] - 200.0) for s in out_j[1:-1])
        self.assertLess(smooth_dev, raw_dev * 0.5)

        # 3) Sharp 90-degree corner (cos_angle == 0.0 < 0.2) is preserved untouched
        corner_pts = [
            (100.0, 100.0),
            (120.0, 100.0),
            (140.0, 100.0),  # sharp 90-degree corner
            (140.0, 120.0),
            (140.0, 140.0),
        ]
        s_corner = ActiveStroke(uid=3, color="#ffffff", width=5)
        for idx, pt in enumerate(corner_pts):
            s_corner.append(Sample(pt, idx * 20_000_000, 0.18))
        out_c = s_corner.finalized(opening=False, start_ratio=0.25)
        self.assertEqual(out_c[0].point, corner_pts[0])
        self.assertEqual(out_c[2].point, (140.0, 100.0))
        self.assertEqual(out_c[-1].point, corner_pts[-1])

    def test_freehand_and_shape_document_limit(self):
        drawing = StrokeEngine()
        drawing.add_graph_strokes([[(0, 0)] * 39_998])
        drawing.tool = "shape"
        drawing.handle(point("begin", 0, 0), 0.28)
        drawing.handle(point("point", 1, 10), 0.28)
        drawing.finish()
        self.assertEqual(drawing.point_count, 40_000)
        self.assertTrue(drawing.undo())
        self.assertEqual(drawing.point_count, 39_998)
        drawing.tool = "pen"
        drawing.handle(point("begin", 2, 20), 0.28)
        drawing.finish()
        self.assertEqual(drawing.point_count, 39_999)

        for count in (39_999, 40_000):
            drawing.tool = "shape"
            self.assertEqual(drawing.handle(point("begin", 3, 30), 0.28), "document_limit")
            drawing.handle(point("point", 4, 40), 0.28)
            drawing.finish()
            self.assertEqual(drawing.point_count, count)
            drawing.tool = "pen"
            self.assertEqual(drawing.handle(point("begin", 5, 50), 0.28), "document_limit")
            drawing.handle(point("point", 6, 60), 0.28)
            drawing.finish()
            self.assertEqual(drawing.point_count, 40_000)
            self.assertEqual(sum(len(s.samples) for s in drawing.strokes), 40_000)

        self.assertTrue(drawing.undo())
        self.assertEqual(drawing.point_count, 39_999)
        self.assertTrue(drawing.redo())
        self.assertEqual(drawing.point_count, 40_000)

    def test_graph_capacity_is_atomic_and_preserves_history(self):
        drawing = StrokeEngine()
        drawing.add_graph_strokes([[(0, 0)] * 39_994])
        branches = [[(1, 1)] * 2, [(2, 2)] * 4]
        added = drawing.add_graph_strokes(branches)
        self.assertEqual([len(s.samples) for s in added], [2, 4])
        self.assertEqual(drawing.point_count, 40_000)
        self.assertTrue(drawing.undo())
        self.assertEqual(drawing.point_count, 39_994)

        def state():
            return (list(drawing.strokes), list(drawing.history), list(drawing.redo_stack),
                    drawing.point_count, drawing.history_weight, drawing.redo_weight,
                    drawing.next_uid, drawing.revision)

        prior = state()
        self.assertEqual(drawing.add_graph_strokes([branches[0], [(2, 2)] * 5]), [])
        self.assertEqual(state(), prior)
        self.assertTrue(drawing.redo())
        self.assertEqual(drawing.point_count, 40_000)
        self.assertEqual(drawing.strokes[-2:], added)

        # A rejected graph must not finalize an unrelated in-progress stroke.
        drawing.undo()
        drawing.handle(point("begin", 0, 10), 0.28)
        prior = state()
        self.assertEqual(drawing.add_graph_strokes(branches), [])
        self.assertEqual(state(), prior)
        self.assertTrue(drawing.has_active)
        drawing.finish()
        self.assertEqual(drawing.point_count, 39_995)

    def test_shape_conversion_history_at_document_limit(self):
        drawing = StrokeEngine()
        drawing.add_graph_strokes([[(0, 0)] * 39_996])
        for i in range(4):
            drawing.handle(point("begin" if i == 0 else "point", i, i * 10), 0.28)
        self.assertEqual(drawing.point_count, 40_000)
        self.assertIsNotNone(drawing.convert_last_stroke_to_shape())
        self.assertEqual(drawing.point_count, 39_998)
        self.assertTrue(drawing.undo())
        self.assertEqual(drawing.point_count, 40_000)
        self.assertTrue(drawing.redo())
        self.assertEqual(drawing.point_count, 39_998)

    def test_eraser_sweep_is_one_undo_and_clear_restores(self):
        drawing = StrokeEngine()
        for i, y in enumerate((60, 150, 240)):
            drawing.handle(point("begin", 100 * i, 100, y), 0.28)
            drawing.handle(point("point", 100 * i + 34, 200, y), 0.28)
            drawing.finish()
        original = drawing.strokes[:]
        drawing.eraser = True
        drawing.handle(point("begin", 400, 160, 5), 0.28)
        drawing.handle(point("point", 430, 160, 270), 0.28)
        drawing.finish()
        self.assertEqual(drawing.strokes, [])
        self.assertEqual(drawing.point_count, 0)
        self.assertTrue(drawing.undo())
        self.assertEqual(drawing.strokes, original)
        drawing.clear()
        self.assertFalse(drawing.strokes)
        self.assertTrue(drawing.undo())
        self.assertEqual(drawing.strokes, original)
        self.assertTrue(drawing.undo())
        self.assertEqual(drawing.strokes, original[:2])

    def test_undo_history_is_bounded(self):
        drawing = StrokeEngine()
        for i in range(60):
            drawing.handle(point("begin", i, i), 0.28)
            drawing.finish()
        for _ in range(32):
            self.assertTrue(drawing.undo())
        self.assertFalse(drawing.undo())
        self.assertEqual(len(drawing.strokes), 28)

    def test_clear_undo_restores_at_40k_point_limit(self):
        drawing = StrokeEngine()
        # Fill board right up to MAX_HISTORY_POINTS (40,000 points across 10 strokes of 4,000 pts each)
        for s_idx in range(10):
            base_ns = s_idx * 10_000_000_000
            drawing.handle(PenEvent("begin", base_ns, (10.0, 20.0), 0.18), 0.30)
            for p_idx in range(1, 4000):
                drawing.handle(PenEvent("point", base_ns + p_idx * 1000, (10.0 + p_idx * 2.0, 20.0 + (p_idx % 2) * 2.0), 0.18), 0.30)
            drawing.finish()
        self.assertEqual(drawing.point_count, 40_000)
        drawing.clear()
        self.assertEqual(drawing.strokes, [])
        self.assertEqual(drawing.point_count, 0)
        self.assertTrue(drawing.undo())
        self.assertEqual(len(drawing.strokes), 10)
        self.assertEqual(drawing.point_count, 40_000)

    def test_tail_rejects_multi_point_opening_hooks(self):
        # 2-point opening hook
        drawing = StrokeEngine()
        for ev in (
            point("begin", 0, 100),
            point("point", 20, 115),
            point("point", 40, 125),
            point("point", 55, 122, ratio=0.33),
            point("point", 70, 120, ratio=0.39),
        ):
            drawing.handle(ev, 0.28)
        drawing.handle(PenEvent("end", 95_000_000, opening=True), 0.28)
        self.assertEqual([s.point for s in drawing.strokes[0].samples], [(100, 100), (115, 100), (125, 100)])

        # 3-point opening hook within 9 px
        drawing3 = StrokeEngine()
        for ev in (
            point("begin", 0, 100),
            point("point", 20, 115),
            point("point", 40, 125),
            point("point", 52, 123, ratio=0.31),
            point("point", 64, 121, ratio=0.36),
            point("point", 76, 119, ratio=0.41),
        ):
            drawing3.handle(ev, 0.28)
        drawing3.handle(PenEvent("end", 100_000_000, opening=True), 0.28)
        self.assertEqual([s.point for s in drawing3.strokes[0].samples], [(100, 100), (115, 100), (125, 100)])

    def test_pen_types_rainbow_pointer_shapes_and_redo(self):
        drawing = StrokeEngine()
        drawing.tool = "pointer"
        drawing.handle(point("begin", 0, 100, 100), 0.28)
        drawing.handle(point("point", 20, 200, 200), 0.28)
        drawing.handle(PenEvent("end", 40_000_000), 0.28)
        self.assertEqual(drawing.strokes, [])

        drawing.tool = "pen"
        drawing.pen_type = "highlighter"
        drawing.color = "rainbow"
        drawing.handle(point("begin", 50, 100, 100), 0.28)
        drawing.handle(point("point", 70, 200, 100), 0.28)
        drawing.finish()
        self.assertEqual(drawing.strokes[0].pen_type, "highlighter")
        self.assertEqual(drawing.strokes[0].color, "rainbow")
        self.assertLess(drawing.strokes[0].bounds[1], 100 - 5)

        drawing.tool = "shape"
        for idx, shape in enumerate(("line", "dashed", "arrow", "rect", "ellipse", "triangle")):
            drawing.shape = shape
            drawing.handle(point("begin", 100 + idx * 50, 300, 200), 0.28)
            drawing.handle(point("point", 120 + idx * 50, 420, 320), 0.28)
            self.assertIsNotNone(drawing.active_shape)
            drawing.finish()
            self.assertIsNone(drawing.active_shape)
            self.assertEqual(drawing.strokes[-1].shape, shape)
            self.assertGreaterEqual(len(shape_segments(shape, (300, 200), (420, 320))), 1)

        count = len(drawing.strokes)
        self.assertTrue(drawing.undo())
        self.assertEqual(len(drawing.strokes), count - 1)
        self.assertTrue(drawing.can_redo)
        self.assertTrue(drawing.redo())
        self.assertEqual(len(drawing.strokes), count)

        # Erasing a rectangle by crossing one of its edges
        drawing.tool = "eraser"
        drawing.handle(point("begin", 600, 295, 250), 0.28)
        drawing.handle(point("point", 620, 315, 250), 0.28)
        drawing.finish()
        self.assertTrue(all(s.shape != "rect" for s in drawing.strokes))
        self.assertTrue(drawing.undo())
        self.assertTrue(any(s.shape == "rect" for s in drawing.strokes))
        self.assertTrue(drawing.redo())
        self.assertTrue(all(s.shape != "rect" for s in drawing.strokes))

        # New action clears redo stack
        drawing.tool = "pen"
        drawing.handle(point("begin", 700, 50, 50), 0.28)
        drawing.finish()
        self.assertFalse(drawing.can_redo)
        self.assertFalse(drawing.redo())


class ToolbarTests(unittest.TestCase):
    def test_bounds_anchoring_for_lite_and_studio(self):
        toolbar = AirToolbar()
        studio_fit = Fit.inside((1920, 1080), BOARD_SIZE)
        toolbar.set_bounds(studio_fit)
        self.assertAlmostEqual(toolbar.dock_rect.x, 14.0)

        lite_fit = Fit.inside((640, 480), BOARD_SIZE)
        toolbar.set_bounds(lite_fit)
        self.assertGreaterEqual(toolbar.dock_rect.x, lite_fit.x)
        self.assertLessEqual(toolbar.dock_rect.right, lite_fit.x + lite_fit.width)

    def test_button_application_and_hover_dwell(self):
        toolbar = AirToolbar()
        drawing = StrokeEngine()

        # Open pen popover via hover dwell (600 ms)
        pen_btn = next(b for b in toolbar.dock_buttons if b.id == "dock:pen")
        self.assertIsNone(toolbar.hover(pen_btn.rect.center, 0, False))
        self.assertIsNone(toolbar.hover(pen_btn.rect.center, DWELL_NS // 2, False))
        self.assertGreater(toolbar.dwell_progress, 0.4)
        self.assertEqual(toolbar.hover(pen_btn.rect.center, DWELL_NS, False), "dock:pen")
        # Must not re-fire while staying on same button
        self.assertIsNone(toolbar.hover(pen_btn.rect.center, DWELL_NS * 2, False))

        toolbar.apply("dock:pen", drawing)
        self.assertEqual(toolbar.open_panel, "pen")

        # Dwell suppressed while drawing is active
        self.assertIsNone(toolbar.hover(pen_btn.rect.center, DWELL_NS * 3, True))
        self.assertEqual(toolbar.dwell_progress, 0.0)

        # Select highlighter, rainbow color, and 16 px width
        toolbar.apply("pen_type:highlighter", drawing)
        toolbar.apply("color:rainbow", drawing)
        toolbar.apply("width:16", drawing)
        self.assertEqual((drawing.tool, drawing.pen_type, drawing.color, drawing.width), ("pen", "highlighter", "rainbow", 16))

        # Shape selection closes popover and activates shape mode
        toolbar.apply("dock:shape", drawing)
        self.assertEqual(toolbar.open_panel, "shape")
        toolbar.apply("shape:triangle", drawing)
        self.assertEqual((drawing.tool, drawing.shape), ("shape", "triangle"))
        self.assertIsNone(toolbar.open_panel)

        # Eraser size + undo/redo/clear + pointer + collapse
        toolbar.apply("dock:eraser", drawing)
        self.assertEqual(toolbar.open_panel, "eraser")
        toolbar.apply("eraser_size:32", drawing)
        self.assertEqual((drawing.tool, drawing.eraser_radius), ("eraser", 32))
        toolbar.apply("dock:pointer", drawing)
        self.assertEqual(drawing.tool, "pointer")
        toolbar.apply("dock:collapse", drawing)
        self.assertTrue(toolbar.collapsed)
        self.assertEqual(len(toolbar.dock_buttons), 1)
        toolbar.apply("dock:collapse", drawing)
        self.assertFalse(toolbar.collapsed)


class PipelineTests(unittest.TestCase):
    def test_latest_mailbox_overwrites_and_keeps_last(self):
        mailbox = LatestFrame()
        mailbox.publish(10, "a")
        mailbox.publish(20, "b")
        newest = mailbox.claim(0)
        self.assertEqual((newest.sequence, newest.pixels), (2, "b"))
        self.assertEqual(mailbox.overwritten, 1)
        mailbox.publish(30, "c")
        mailbox.close()
        self.assertEqual(mailbox.claim(2).pixels, "c")
        self.assertIsNone(mailbox.claim(3))
        self.assertIsNone(mailbox.publish(40, "d"))

    def test_observation_buffer_is_bounded(self):
        buffer = Observations(capacity=2)
        for i in range(5):
            buffer.publish(i)
        self.assertEqual(buffer.drain(), ((3, 4), 3))
        self.assertEqual(buffer.drain(), ((), 0))

    def test_camera_disconnect_releases_and_reports_actual_format(self):
        class FakeCapture:
            released = False
            reads = 0

            def isOpened(self):
                return True

            def set(self, *_):
                return False

            def get(self, *_):
                return 25.0

            def read(self):
                self.reads += 1
                if self.reads == 1:
                    return True, SimpleNamespace(shape=(360, 640, 3))
                return False, None

            def release(self):
                self.released = True

        cap = FakeCapture()
        cv = SimpleNamespace(VideoCapture=lambda *_: cap, CAP_DSHOW=1, CAP_MSMF=2,
                             CAP_ANY=0, CAP_PROP_BUFFERSIZE=1, CAP_PROP_FRAME_WIDTH=2,
                             CAP_PROP_FRAME_HEIGHT=3, CAP_PROP_FPS=4)
        formats = []
        with patch.dict(sys.modules, {"cv2": cv}):
            camera = CameraEngine(Camera(0, "DSHOW"), CameraFormat((1280, 720), 30))
            with self.assertRaisesRegex(OSError, "kesildi"):
                camera.run(Event(), LatestFrame(), formats.append, lambda _: None)
            self.assertTrue(cap.released)
            self.assertEqual(formats, [CameraFormat((640, 360), 25.0)])
            self.assertTrue(list_cameras(Event(), 1))

    def test_camera_normalizes_gray_bgra_mjpg_and_post_read_fps(self):
        props = {}
        frames = [
            (True, SimpleNamespace(ndim=2, shape=(720, 1280), size=720 * 1280)),
            (True, SimpleNamespace(ndim=3, shape=(720, 1280, 4), size=720 * 1280 * 4)),
            (True, SimpleNamespace(ndim=3, shape=(0, 0, 3), size=0)),
        ]

        class FakeCapture:
            def __init__(self):
                self.reads = 0

            def isOpened(self):
                return True

            def set(self, prop, value):
                props[prop] = value
                return True

            def get(self, prop):
                return 0.0 if self.reads == 0 else 30.0

            def read(self):
                item = frames[min(self.reads, len(frames) - 1)]
                self.reads += 1
                return item

            def release(self):
                pass

        cv = SimpleNamespace(
            VideoCapture=lambda *_: FakeCapture(),
            VideoWriter_fourcc=lambda *chars: "".join(chars),
            CAP_DSHOW=1,
            CAP_MSMF=2,
            CAP_ANY=0,
            CAP_PROP_BUFFERSIZE=1,
            CAP_PROP_FOURCC=5,
            CAP_PROP_FRAME_WIDTH=2,
            CAP_PROP_FRAME_HEIGHT=3,
            CAP_PROP_FPS=4,
            COLOR_GRAY2BGR=10,
            COLOR_BGRA2BGR=11,
            cvtColor=lambda arr, code: SimpleNamespace(
                ndim=3, shape=(arr.shape[0], arr.shape[1], 3), size=arr.shape[0] * arr.shape[1] * 3, code=code
            ),
        )
        formats, codes = [], []
        with patch.dict(sys.modules, {"cv2": cv}):
            camera = CameraEngine(Camera(0, "DSHOW"), CameraFormat((1280, 720), 30))
            with self.assertRaisesRegex(OSError, "kesildi"):
                for _, pixels in camera.capture(Event(), formats.append):
                    codes.append((pixels.shape, pixels.code))
        self.assertEqual(props[5], "MJPG")
        self.assertEqual(formats, [CameraFormat((1280, 720), 30.0)])
        self.assertEqual(codes, [((720, 1280, 3), 10), ((720, 1280, 3), 11)])

    def test_tracking_uses_buffer_and_handles_empty_gray_bgra(self):
        captured_options = {}
        cvt_codes = []

        class FakeLandmarker:
            def detect_for_video(self, image, timestamp):
                return SimpleNamespace(hand_landmarks=[])

            def close(self):
                pass

        fake_mp = SimpleNamespace(
            ImageFormat=SimpleNamespace(SRGB="SRGB"),
            Image=lambda image_format, data: (image_format, data),
            tasks=SimpleNamespace(
                BaseOptions=SimpleNamespace(
                    Delegate=SimpleNamespace(CPU="CPU"),
                    __call__=None,
                ),
                vision=SimpleNamespace(
                    RunningMode=SimpleNamespace(VIDEO="VIDEO"),
                    HandLandmarkerOptions=lambda **kw: kw,
                    HandLandmarker=SimpleNamespace(
                        create_from_options=lambda opts: captured_options.setdefault("opts", opts) and FakeLandmarker()
                    ),
                ),
            ),
        )
        fake_mp.tasks.BaseOptions = lambda **kw: kw
        fake_mp.tasks.BaseOptions.Delegate = SimpleNamespace(CPU="CPU")

        def fake_cvt(frame, code):
            cvt_codes.append(code)
            return SimpleNamespace(shape=(frame.shape[0], frame.shape[1], 3))

        fake_cv = SimpleNamespace(
            INTER_AREA=1,
            COLOR_GRAY2RGB=20,
            COLOR_BGRA2RGB=21,
            COLOR_BGR2RGB=22,
            resize=lambda frame, size, interpolation: SimpleNamespace(
                ndim=getattr(frame, "ndim", 3),
                shape=(size[1], size[0], *frame.shape[2:]),
                size=size[0] * size[1],
            ),
            cvtColor=fake_cvt,
        )

        with TemporaryDirectory() as directory:
            model = Path(directory) / "Türkçe Klasör" / "hand_landmarker.task"
            model.parent.mkdir(parents=True)
            model.write_bytes(b"fake-model-bytes")
            with patch.dict(sys.modules, {"cv2": fake_cv, "mediapipe": fake_mp}):
                with HandTrackingEngine(model) as tracker:
                    self.assertEqual(captured_options["opts"]["base_options"]["model_asset_buffer"], b"fake-model-bytes")
                    self.assertNotIn("model_asset_path", captured_options["opts"]["base_options"])
                    empty_obs, empty_ms = tracker.detect(SimpleNamespace(shape=(0, 0, 3), size=0), 1000, 320)
                    self.assertEqual((empty_obs.frame_size, empty_ms), ((0, 0), 0.0))
                    gray_obs, _ = tracker.detect(SimpleNamespace(ndim=2, shape=(240, 320), size=240 * 320), 2000, 320)
                    bgra_obs, _ = tracker.detect(SimpleNamespace(ndim=3, shape=(240, 320, 4), size=240 * 320 * 4), 3000, 320)
                    self.assertEqual(gray_obs.frame_size, (320, 240))
                    self.assertEqual(bgra_obs.frame_size, (320, 240))
        self.assertEqual(cvt_codes, [20, 21])

    def test_pipeline_skips_old_frames_and_releases_both_workers(self):
        ready, camera_closed, tracking_closed, observed = (Event() for _ in range(4))

        class FakeCamera:
            def run(self, stop, frames, on_format, on_frame):
                try:
                    for index in range(1, 7):
                        frames.publish(index, "frame")
                    ready.set()
                    stop.wait(2)
                finally:
                    camera_closed.set()

        class FakeTracker:
            def __init__(self, path):
                pass

            def __enter__(self):
                if not ready.wait(1):
                    raise AssertionError("No frames")
                return self

            def __exit__(self, *_):
                tracking_closed.set()

            def detect(self, frame, time_ns, width):
                observed.set()
                return hand(time_ns, 0.8), 0.0

        metrics = Telemetry()
        pipe = CameraPipeline(FakeCamera(), 320, None, metrics, FakeTracker)
        pipe.start()
        try:
            self.assertTrue(observed.wait(2))
        finally:
            pipe.shutdown()
            self.assertTrue(pipe.join(2))
        self.assertTrue(camera_closed.is_set() and tracking_closed.is_set())
        self.assertEqual(metrics.snapshot()["skipped"], 5)
        self.assertEqual(pipe.frames.overwritten, 5)
        self.assertEqual(pipe.output.drain()[0][0].time_ns, 6_000_000)

    def test_pipeline_pairs_tracked_frames_by_timestamp_and_prunes_old(self):
        from time import monotonic, sleep

        publish_2, frame2_published, allow_track_2 = (Event() for _ in range(3))

        class FakeCamera:
            def run(self, stop, frames, on_format, on_frame):
                frames.publish(10_000_000, "f1")
                if publish_2.wait(2):
                    frames.publish(20_000_000, "f2")
                    frame2_published.set()
                stop.wait(2)

        class FakeTracker:
            def __init__(self, path):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def detect(self, frame, time_ns, width):
                if time_ns == 20_000_000:
                    allow_track_2.wait(2)
                return HandObservation(time_ns, (640, 480), ()), 0.0

        def wait_obs(pipe, timeout=2.0):
            deadline = monotonic() + timeout
            while monotonic() < deadline:
                items, _ = pipe.output.drain()
                if items:
                    return items[-1]
                sleep(0.005)
            raise AssertionError("Timed out waiting for observation")

        pipe = CameraPipeline(FakeCamera(), 320, None, Telemetry(), FakeTracker)
        pipe.start()
        try:
            obs1 = wait_obs(pipe)
            self.assertEqual(obs1.time_ns, 10_000_000)
            publish_2.set()
            self.assertTrue(frame2_published.wait(2))
            # Camera is already ahead on f2 while obs1 corresponds to f1
            self.assertEqual(pipe.frames.peek().pixels, "f2")
            matched1 = pipe.tracked_frame(obs1.time_ns)
            self.assertIsNotNone(matched1)
            self.assertEqual(matched1.pixels, "f1")

            allow_track_2.set()
            obs2 = wait_obs(pipe)
            self.assertEqual(obs2.time_ns, 20_000_000)
            matched2 = pipe.tracked_frame(obs2.time_ns)
            self.assertIsNotNone(matched2)
            self.assertEqual(matched2.pixels, "f2")
            # Matching newer frame prunes older cached tracked frames
            self.assertEqual(len(pipe._tracked_frames), 1)
        finally:
            publish_2.set()
            allow_track_2.set()
            pipe.shutdown()
            self.assertTrue(pipe.join(2))


class ToolTests(unittest.TestCase):
    def test_missing_model_reports_directory(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "hand_landmarker.task"
            with self.assertRaisesRegex(FileNotFoundError, "hand_landmarker.task") as error:
                require_model(path)
            self.assertIn(directory, str(error.exception))

    def test_profiles_and_telemetry_percentiles(self):
        measured = latency([1, 2, 3, 80])
        self.assertEqual((measured.p50, measured.p95, measured.p99), (2, 80, 80))
        self.assertEqual(PROFILES["Lite"].camera_size, (640, 480))
        self.assertEqual(PROFILES["Balanced"].tracking_width, 480)

    def test_synthetic_benchmark_both_modes(self):
        for mode in ("max", "realtime"):
            command = [sys.executable, str(ROOT / "tools" / "benchmark.py"), "--mode",
                       mode, "--seconds", "0.85", "--profile", "Lite"]
            process = subprocess.run(command, capture_output=True, text=True, check=True, timeout=8)
            report = json.loads(process.stdout)[0]
            self.assertIsNone(report["model_ms"])
            self.assertEqual(report["captured_frames"], 26)
            self.assertEqual(report["captured_frames"] - report["processed_frames"],
                             report["skipped_frames"])
            self.assertEqual(report["completed_strokes"], 1)
            self.assertGreater(report["processing_ms"]["p50"], 0)
            self.assertFalse(report["board_limit_reached"])

    def test_benchmark_read_labels_rejects_missing_coords_with_value_error(self):
        sys.path.insert(0, str(ROOT / "tools"))
        try:
            import benchmark

            with TemporaryDirectory() as directory:
                csv_path = Path(directory) / "labels.csv"
                csv_path.write_text("frame,detected,x,y\n1,1,,0.5\n", encoding="utf-8")
                with self.assertRaises(ValueError):
                    benchmark.read_labels(csv_path)
        finally:
            sys.path.pop(0)

    def test_ui_avoids_widget_width_shadowing_and_latency_rejection(self):
        ui_source = (ROOT / "src" / "geoair" / "ui.py").read_text(encoding="utf-8")
        tree = ast.parse(ui_source)
        assigned_attrs = {
            node.targets[0].attr
            for node in ast.walk(tree)
            if isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Attribute)
            and isinstance(node.targets[0].value, ast.Name)
            and node.targets[0].value.id == "self"
        }
        self.assertNotIn("width", assigned_attrs)
        self.assertIn("discard_inflight", ui_source)
        self.assertNotIn("now - observation.time_ns > TRACKING_GAP_NS", ui_source)
