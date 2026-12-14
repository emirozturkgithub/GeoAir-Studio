import unittest

from geoair.drawing import StrokeEngine
from geoair.gestures import PenEvent
from geoair.pages import PageManager


def _draw_line(engine: StrokeEngine, x0: float, y0: float, x1: float, y1: float, t0: int = 1_000):
    engine.tool = "pen"
    engine.handle(PenEvent("begin", t0, (x0, y0), 0.2), 0.28)
    engine.handle(PenEvent("point", t0 + 10_000_000, ((x0 + x1) / 2, (y0 + y1) / 2), 0.2), 0.28)
    engine.handle(PenEvent("point", t0 + 20_000_000, (x1, y1), 0.2), 0.28)
    engine.handle(PenEvent("end", t0 + 30_000_000, None, None, opening=False), 0.28)


class SelectAndLaserTests(unittest.TestCase):
    def test_laser_leaves_no_strokes_or_history(self):
        engine = StrokeEngine()
        engine.tool = "laser"
        engine.handle(PenEvent("begin", 100, (100.0, 100.0), 0.2), 0.28)
        engine.handle(PenEvent("point", 200, (250.0, 180.0), 0.2), 0.28)
        engine.handle(PenEvent("end", 300, None, None), 0.28)
        self.assertEqual(len(engine.strokes), 0)
        self.assertEqual(engine.point_count, 0)
        self.assertFalse(engine.can_undo)

    def test_single_stroke_select_drag_and_undo_redo(self):
        engine = StrokeEngine()
        _draw_line(engine, 100.0, 100.0, 200.0, 100.0)
        self.assertEqual(len(engine.strokes), 1)
        orig_first = engine.strokes[0].samples[0].point

        engine.tool = "select"
        engine.handle(PenEvent("begin", 1_000, (150.0, 102.0), 0.2), 0.28)
        self.assertEqual(len(engine.selected_uids), 1)
        engine.handle(PenEvent("point", 2_000, (200.0, 142.0), 0.2), 0.28)
        engine.handle(PenEvent("end", 3_000, None, None), 0.28)

        moved_first = engine.strokes[0].samples[0].point
        self.assertAlmostEqual(moved_first[0], orig_first[0] + 50.0, places=3)
        self.assertAlmostEqual(moved_first[1], orig_first[1] + 40.0, places=3)

        # Undo restores original position
        self.assertTrue(engine.undo())
        self.assertAlmostEqual(engine.strokes[0].samples[0].point[0], orig_first[0], places=3)
        self.assertAlmostEqual(engine.strokes[0].samples[0].point[1], orig_first[1], places=3)

        # Redo reapplies move
        self.assertTrue(engine.redo())
        self.assertAlmostEqual(engine.strokes[0].samples[0].point[0], orig_first[0] + 50.0, places=3)
        self.assertAlmostEqual(engine.strokes[0].samples[0].point[1], orig_first[1] + 40.0, places=3)

    def test_marquee_multi_select_drag_and_delete(self):
        engine = StrokeEngine()
        _draw_line(engine, 100.0, 100.0, 160.0, 100.0, t0=1_000)
        _draw_line(engine, 100.0, 150.0, 160.0, 150.0, t0=50_000_000)
        _draw_line(engine, 500.0, 500.0, 560.0, 500.0, t0=100_000_000)
        self.assertEqual(len(engine.strokes), 3)

        # Marquee around the first two strokes
        engine.tool = "select"
        engine.handle(PenEvent("begin", 1_000, (80.0, 80.0), 0.2), 0.28)
        engine.handle(PenEvent("point", 2_000, (190.0, 180.0), 0.2), 0.28)
        self.assertIsNotNone(engine.select_box)
        engine.handle(PenEvent("end", 3_000, None, None), 0.28)
        self.assertIsNone(engine.select_box)
        self.assertEqual(len(engine.selected_uids), 2)

        # Drag inside selection bounding box
        bounds = engine.selection_bounds()
        self.assertIsNotNone(bounds)
        cx = (bounds[0] + bounds[2]) / 2
        cy = (bounds[1] + bounds[3]) / 2
        engine.handle(PenEvent("begin", 4_000, (cx, cy), 0.2), 0.28)
        engine.handle(PenEvent("point", 5_000, (cx + 30.0, cy - 20.0), 0.2), 0.28)
        engine.handle(PenEvent("end", 6_000, None, None), 0.28)

        # Third stroke untouched
        untouched = [s for s in engine.strokes if s.uid not in engine.selected_uids]
        self.assertEqual(len(untouched), 1)
        self.assertAlmostEqual(untouched[0].samples[0].point[0], 500.0, places=3)

        # Delete the two selected strokes
        removed = engine.delete_selected()
        self.assertEqual(removed, 2)
        self.assertEqual(len(engine.strokes), 1)
        self.assertEqual(len(engine.selected_uids), 0)

        # Undo restores deleted strokes
        self.assertTrue(engine.undo())
        self.assertEqual(len(engine.strokes), 3)

    def test_page_switch_clears_selection(self):
        engine = StrokeEngine()
        pm = PageManager()
        _draw_line(engine, 100.0, 100.0, 200.0, 100.0)
        engine.selected_uids = {engine.strokes[0].uid}
        pm.add_page(engine, None)
        self.assertEqual(len(engine.selected_uids), 0)
        pm.prev_page(engine, None)
        self.assertEqual(len(engine.selected_uids), 0)


if __name__ == "__main__":
    unittest.main()
