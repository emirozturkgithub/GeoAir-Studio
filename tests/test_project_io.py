import tempfile
import unittest
from pathlib import Path

from geoair.drawing import StrokeEngine
from geoair.gestures import PenEvent
from geoair.pages import PageManager
from geoair.project_io import load_project, save_project


class ProjectIOTests(unittest.TestCase):
    def test_save_and_load_multipage_project_roundtrip(self):
        engine = StrokeEngine()
        pm = PageManager(initial_guide="axes", initial_guide_scale=1.25)

        # Page 1: freehand stroke + graph stroke with label
        engine.tool = "pen"
        engine.color = "#e53935"
        engine.width = 6
        engine.handle(PenEvent("begin", 1000, (100.0, 120.0), 0.2), 0.28)
        engine.handle(PenEvent("point", 2000, (240.0, 180.0), 0.2), 0.28)
        engine.handle(PenEvent("end", 3000, None, None), 0.28)
        engine.add_graph_strokes(
            [[(400.0, 400.0), (500.0, 300.0), (600.0, 200.0)]],
            label="y = x",
            label_point=(520.0, 280.0),
            color="#38bdf8",
        )

        # Page 2: shape stroke
        pm.add_page(engine, None)
        engine.tool = "shape"
        engine.shape = "triangle"
        engine.handle(PenEvent("begin", 4000, (300.0, 200.0), 0.2), 0.28)
        engine.handle(PenEvent("point", 5000, (500.0, 420.0), 0.2), 0.28)
        engine.handle(PenEvent("end", 6000, None, None), 0.28)
        pm.snapshot_from(engine, None)

        with tempfile.TemporaryDirectory() as td:
            out_file = save_project(
                Path(td) / "ders_notu",
                pm.pages,
                current_index=1,
                workspace_mode="work",
            )
            self.assertEqual(out_file.suffix, ".geoair")
            self.assertTrue(out_file.is_file())

            loaded_pages, cur_idx, ws_mode = load_project(out_file)
            self.assertEqual(len(loaded_pages), 2)
            self.assertEqual(cur_idx, 1)
            self.assertEqual(ws_mode, "work")
            self.assertEqual(loaded_pages[0].guide, "axes")
            self.assertAlmostEqual(loaded_pages[0].guide_scale, 1.25, places=2)
            self.assertEqual(len(loaded_pages[0].strokes), 2)
            self.assertEqual(loaded_pages[0].strokes[1].label, "y = x")
            self.assertTrue(loaded_pages[0].strokes[1].is_graph)
            self.assertEqual(len(loaded_pages[1].strokes), 1)
            self.assertEqual(loaded_pages[1].strokes[0].shape, "triangle")

    def test_invalid_project_raises(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.geoair"
            bad.write_text('{"format": "other"}', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_project(bad)


if __name__ == "__main__":
    unittest.main()
