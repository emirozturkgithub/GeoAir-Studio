import unittest

from geoair.config import BOARD_SIZE
from geoair.drawing import StrokeEngine
from geoair.gestures import PenEvent
from geoair.pages import PageManager


def _draw_stroke(engine: StrokeEngine, pts: list[tuple[float, float]]):
    engine.tool = "pen"
    t = 1_000
    engine.handle(PenEvent("begin", t, pts[0], 0.2), 0.28)
    for pt in pts[1:]:
        t += 10_000_000
        engine.handle(PenEvent("point", t, pt, 0.2), 0.28)
    engine.handle(PenEvent("end", t + 10_000_000, None, None, opening=False), 0.28)


class ModesAndSymmetryTests(unittest.TestCase):
    def test_symmetry_creates_mirrored_pair_and_atomic_undo_redo(self):
        engine = StrokeEngine()
        engine.symmetry = True
        _draw_stroke(engine, [(200.0, 150.0), (260.0, 220.0), (300.0, 260.0)])
        self.assertEqual(len(engine.strokes), 2)

        orig, mirror = engine.strokes[0], engine.strokes[1]
        self.assertAlmostEqual(orig.samples[0].point[0], 200.0, places=3)
        self.assertAlmostEqual(mirror.samples[0].point[0], BOARD_SIZE[0] - 200.0, places=3)
        self.assertAlmostEqual(mirror.samples[0].point[1], 150.0, places=3)
        self.assertAlmostEqual(mirror.samples[-1].point[0], BOARD_SIZE[0] - 300.0, places=3)

        # Single undo removes both strokes atomically
        self.assertTrue(engine.undo())
        self.assertEqual(len(engine.strokes), 0)
        self.assertEqual(engine.point_count, 0)

        # Single redo restores both strokes atomically
        self.assertTrue(engine.redo())
        self.assertEqual(len(engine.strokes), 2)

    def test_separate_work_and_free_canvases(self):
        engine = StrokeEngine()
        work_pm = PageManager(initial_guide="grid")
        free_pm = PageManager(initial_guide="none")

        # Draw on Work canvas
        _draw_stroke(engine, [(100.0, 100.0), (180.0, 120.0)])
        self.assertEqual(len(engine.strokes), 1)

        # Switch to Free canvas
        work_pm.snapshot_from(engine, None)
        free_pm.restore_to(0, engine, None)
        self.assertEqual(len(engine.strokes), 0)

        # Draw 2 strokes with symmetry on Free canvas
        engine.symmetry = True
        _draw_stroke(engine, [(300.0, 200.0), (360.0, 250.0)])
        self.assertEqual(len(engine.strokes), 2)

        # Switch back to Work canvas -> original 1 stroke preserved
        free_pm.snapshot_from(engine, None)
        work_pm.restore_to(0, engine, None)
        self.assertEqual(len(engine.strokes), 1)
        self.assertAlmostEqual(engine.strokes[0].samples[0].point[0], 100.0, places=3)


if __name__ == "__main__":
    unittest.main()
