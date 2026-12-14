import tempfile
import unittest
from pathlib import Path

from geoair.autosave import clear_autosave, has_recoverable_autosave, write_autosave
from geoair.drawing import StrokeEngine
from geoair.pages import PageManager
from geoair.project_io import load_project, save_project


class DailyUsabilityPackTests(unittest.TestCase):
    def test_text_stroke_add_move_delete_undo_redo(self):
        engine = StrokeEngine()
        s = engine.add_text_stroke("Pisagor Teoremi:\na² + b² = c²", (300.0, 200.0), color="#2563EB", font_size=24)
        self.assertIsNotNone(s)
        self.assertEqual(s.shape, "text")
        self.assertEqual(s.label, "Pisagor Teoremi:\na² + b² = c²")
        self.assertEqual(len(engine.strokes), 1)

        # Empty text rejected cleanly
        self.assertIsNone(engine.add_text_stroke("   \n ", (100.0, 100.0)))

        # Select & move works on text stroke
        engine.selected_uids = {s.uid}
        orig_x = s.samples[0].point[0]
        self.assertTrue(engine.translate_selected(40.0, 25.0))
        moved = engine.strokes[0]
        self.assertAlmostEqual(moved.samples[0].point[0], orig_x + 40.0, places=3)
        self.assertEqual(moved.shape, "text")
        self.assertEqual(moved.label, s.label)

        # Delete & Undo restores text cleanly
        self.assertEqual(engine.delete_selected(), 1)
        self.assertEqual(len(engine.strokes), 0)
        self.assertTrue(engine.undo())
        self.assertEqual(len(engine.strokes), 1)
        self.assertEqual(engine.strokes[0].label, s.label)

    def test_text_stroke_persists_in_geoair_project_and_autosave(self):
        with tempfile.TemporaryDirectory() as td:
            autosave_path = Path(td) / "autosave_recovery.geoair"
            work_pm = PageManager()

            # Empty notebook does not write recovery file
            self.assertFalse(write_autosave(autosave_path, work_pm.pages, current_index=0, workspace_mode="work"))
            self.assertFalse(has_recoverable_autosave(autosave_path))

            # Add a text stroke to work page 1
            engine = StrokeEngine()
            engine.add_text_stroke("Ders 1: Türev", (120.0, 100.0), color="#DC2626", font_size=26)
            work_pm.pages[0].strokes = list(engine.strokes)

            # Write atomic autosave and verify recovery
            self.assertTrue(write_autosave(autosave_path, work_pm.pages, current_index=0, workspace_mode="work"))
            self.assertTrue(has_recoverable_autosave(autosave_path))
            self.assertFalse(autosave_path.with_name(autosave_path.name + ".tmp").exists())

            pages, cur_idx, mode = load_project(autosave_path)
            self.assertEqual(mode, "work")
            self.assertEqual(cur_idx, 0)
            self.assertEqual(len(pages[0].strokes), 1)
            self.assertEqual(pages[0].strokes[0].shape, "text")
            self.assertEqual(pages[0].strokes[0].label, "Ders 1: Türev")

            # Clean exit clears recovery file
            clear_autosave(autosave_path)
            self.assertFalse(has_recoverable_autosave(autosave_path))

            # Explicit save_project roundtrip also preserves text
            proj_path = Path(td) / "ders_notu.geoair"
            save_project(proj_path, work_pm.pages, current_index=0, workspace_mode="work")
            p2, _, _ = load_project(proj_path)
            self.assertEqual(p2[0].strokes[0].label, "Ders 1: Türev")


if __name__ == "__main__":
    unittest.main()
