from pathlib import Path
import unittest
from types import SimpleNamespace

from geoair.drawing import StrokeEngine
from geoair.gestures import PenEvent
from geoair.pages import PageManager


def _dummy_board(guide="grid", guide_scale=1.0):
    return SimpleNamespace(
        bg_image=None,
        bg_image_rect=None,
        bg_image_scale=1.0,
        bg_image_opacity=1.0,
        bg_image_selected=False,
        guide=guide,
        guide_scale=guide_scale,
        update=lambda: None,
    )


class PageManagerTests(unittest.TestCase):
    def test_add_switch_and_preserve_strokes_and_tool(self):
        eng = StrokeEngine()
        board = _dummy_board("grid", 1.0)
        pm = PageManager("grid", 1.0)

        eng.color = "#e53935"
        eng.width = 9
        eng.handle(PenEvent("begin", 1_000, (40.0, 40.0), None), 0.28)
        eng.handle(PenEvent("point", 1_500, (120.0, 90.0), None), 0.28)
        eng.handle(PenEvent("end", 2_000, (120.0, 90.0), None), 0.28)
        self.assertEqual(len(eng.strokes), 1)

        pm.add_page(eng, board)
        self.assertEqual(pm.count, 2)
        self.assertEqual(pm.current_index, 1)
        self.assertEqual(len(eng.strokes), 0)
        self.assertEqual(eng.color, "#e53935")
        self.assertEqual(eng.width, 9)

        board.guide = "axes"
        for i in range(2):
            t = (i + 3) * 1_000
            eng.handle(PenEvent("begin", t, (10.0, 10.0 + i * 20), None), 0.28)
            eng.handle(PenEvent("point", t + 200, (90.0, 50.0 + i * 20), None), 0.28)
            eng.handle(PenEvent("end", t + 400, (90.0, 50.0 + i * 20), None), 0.28)
        self.assertEqual(len(eng.strokes), 2)

        self.assertTrue(pm.prev_page(eng, board))
        self.assertEqual(pm.current_index, 0)
        self.assertEqual(len(eng.strokes), 1)
        self.assertEqual(board.guide, "grid")

        self.assertTrue(pm.next_page(eng, board))
        self.assertEqual(pm.current_index, 1)
        self.assertEqual(len(eng.strokes), 2)
        self.assertEqual(board.guide, "axes")

    def test_delete_page_falls_back_cleanly(self):
        eng = StrokeEngine()
        board = _dummy_board()
        pm = PageManager()
        pm.add_page(eng, board)
        self.assertEqual(pm.count, 2)
        self.assertTrue(pm.delete_current_page(eng, board))
        self.assertEqual(pm.count, 1)
        self.assertEqual(pm.current_index, 0)



    def test_restore_recomputes_bg_base_size(self):
        class DummyImg:
            def isNull(self): return False
            def width(self): return 800
            def height(self): return 600

        class DummyBoard:
            bg_image = None
            bg_image_rect = None
            bg_image_scale = 1.0
            bg_image_opacity = 1.0
            bg_image_selected = False
            _bg_base_size = None
            guide = "grid"
            guide_scale = 1.0
            def update(self): pass

        engine = StrokeEngine()
        board = DummyBoard()
        pm = PageManager()
        board.bg_image = DummyImg()
        pm.add_page(engine, board)
        self.assertIsNone(board._bg_base_size)
        pm.prev_page(engine, board)
        self.assertIsNotNone(board._bg_base_size)
        self.assertAlmostEqual(board._bg_base_size[0] / board._bg_base_size[1], 800 / 600, places=2)


    def test_rename_and_delete_any_page_and_project_title_roundtrip(self):
        import tempfile
        from geoair.project_io import load_project, save_project

        eng = StrokeEngine()
        pm = PageManager()
        pm.rename_page(0, "Parabol Özeti")
        pm.add_page(eng, None, title="Soru 1 · PDF")
        pm.add_page(eng, None, title="Soru 2 · Çözüm")
        self.assertEqual([p.title for p in pm.pages], ["Parabol Özeti", "Soru 1 · PDF", "Soru 2 · Çözüm"])
        self.assertEqual(pm.current_index, 2)

        # Delete first page while staying on the last page
        self.assertTrue(pm.delete_page(0, eng, None))
        self.assertEqual(pm.count, 2)
        self.assertEqual(pm.current_index, 1)
        self.assertEqual([p.title for p in pm.pages], ["Soru 1 · PDF", "Soru 2 · Çözüm"])

        # Round-trip save/load preserves page titles
        with tempfile.TemporaryDirectory() as tmp:
            proj_path = Path(tmp) / "ders.geoair"
            save_project(proj_path, pm.pages, current_index=pm.current_index, workspace_mode="work")
            loaded_pages, loaded_idx, _mode = load_project(proj_path)
            self.assertEqual(loaded_idx, 1)
            self.assertEqual([p.title for p in loaded_pages], ["Soru 1 · PDF", "Soru 2 · Çözüm"])


if __name__ == "__main__":
    unittest.main()
