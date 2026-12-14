from importlib.util import find_spec
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from geoair.config import BOARD_SIZE
from geoair.drawing import StrokeEngine
from geoair.geometry import Fit
from geoair.toolbar import AirToolbar, ODAK_COLORS


class BottomCapsuleTests(unittest.TestCase):
    def test_bottom_capsule_fits_16_9_and_4_3_and_popovers_open_above(self):
        drawing = StrokeEngine()
        for size in ((1280, 720), (640, 480)):
            area = Fit.inside(size, BOARD_SIZE)
            toolbar = AirToolbar(area=area, dock_position="bottom")
            self.assertGreaterEqual(toolbar.dock_rect.x, area.x)
            self.assertLessEqual(toolbar.dock_rect.right, area.x + area.width)
            self.assertGreater(toolbar.dock_rect.y, area.y + area.height * 0.6)

            pen_btn = next(b for b in toolbar.dock_buttons if b.id == "dock:pen")
            self.assertIsNotNone(toolbar.hit_test(pen_btn.rect.center))
            toolbar.apply("dock:pen", drawing)
            self.assertIsNotNone(toolbar.popover_rect)
            self.assertLess(toolbar.popover_rect.bottom, toolbar.dock_rect.y)

            swatch = next(b for b in toolbar.dock_buttons if b.id == f"color:{ODAK_COLORS[0]}")
            toolbar.apply(swatch.id, drawing)
            self.assertEqual(drawing.color, ODAK_COLORS[0])


@unittest.skipUnless(find_spec("PySide6"), "PySide6-Essentials kurulu değil.")
class ModernLayoutQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_studio_ders_odak_layouts_render_and_sync_controls(self):
        from geoair.ui import MainWindow, STUDIO_COLORS

        window = MainWindow(auto_scan=False, default_layout="studio")
        window.show()
        self.app.processEvents()
        try:
            # Default Studio layout
            self.assertEqual(window.layout_mode, "studio")
            self.assertFalse(window.studio_rail.isHidden())
            self.assertFalse(window.studio_inspector.isHidden())
            self.assertTrue(window.ders_bar.isHidden())
            self.assertEqual(window.toolbar.dock_position, "left")
            window.grab()

            # Slider <-> spinbox sync & Studio swatch color selection
            window.width_slider.setValue(14)
            self.assertEqual((window.drawing.width, window.width_spin.value()), (14, 14))
            window.studio_color_buttons[STUDIO_COLORS[2]].click()
            self.assertEqual(window.drawing.color, STUDIO_COLORS[2])

            # Ders layout
            window.set_layout_mode("ders")
            self.app.processEvents()
            self.assertTrue(window.studio_rail.isHidden())
            self.assertTrue(window.studio_inspector.isHidden())
            self.assertFalse(window.ders_bar.isHidden())
            self.assertIn(window.toolbar.theme, ("obsidian", "nordic"))
            window.grab()

            # Odak layout
            window.set_layout_mode("odak")
            self.app.processEvents()
            self.assertTrue(window.studio_rail.isHidden())
            self.assertTrue(window.studio_inspector.isHidden())
            self.assertTrue(window.ders_bar.isHidden())
            self.assertEqual(window.toolbar.dock_position, "bottom")
            self.assertFalse(window.toolbar.collapsed)
            self.assertEqual(window.board.camera_status_pill, "Kamera kapalı")
            window.grab()

            # Settings drawer toggle works across layouts
            window.settings_toggle.setChecked(True)
            self.assertFalse(window.settings_drawer.isHidden())
            window.settings_toggle.setChecked(False)
            self.assertTrue(window.settings_drawer.isHidden())
        finally:
            window.close()


class UiConfigAndQssTests(unittest.TestCase):
    def test_default_settings_use_procreate_dark_and_first_launch_prompt(self):
        import json
        from pathlib import Path
        cfg = json.loads((Path(__file__).resolve().parents[1] / "geoair_settings.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg.get("ui_theme"), "goodnotes_light")
        self.assertFalse(cfg.get("theme_chosen"))
        self.assertEqual(cfg.get("active_margin"), 0.0)
        self.assertTrue(cfg.get("palm_eraser"))

    def test_build_qss_renders_all_three_themes_without_format_errors(self):
        import ast
        from pathlib import Path
        ui_src = (Path(__file__).resolve().parents[1] / "src/geoair/ui.py").read_text(encoding="utf-8")
        tree = ast.parse(ui_src)
        build_qss = None
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name == "_build_qss":
                ns = {}
                exec(compile(ast.Module(body=[node], type_ignores=[]), "<_build_qss>", "exec"), ns)
                build_qss = ns["_build_qss"]
                break
        self.assertIsNotNone(build_qss)
        q_light = build_qss(True)
        q_apple = build_qss("apple_dark")
        q_notion = build_qss("notion_dark")
        q_goodnotes = build_qss("goodnotes_light")
        q_legacy_dark = build_qss(False)
        self.assertIn("QFrame#DockPopover {", q_light)
        self.assertIn("#F3F2EE", q_goodnotes)
        self.assertIn("#141416", q_apple)
        self.assertIn("#141416", q_legacy_dark)
        self.assertIn("#191919", q_notion)
        self.assertIn("QPushButton#DockRestoreBtn {", q_apple)
        self.assertIn("QDialog#ThemePickerDialog {", q_apple)
        self.assertIn("QPushButton#ThemeSettingBtn {", q_apple)
        # Notion Dark primary action buttons must use dark text (#191919) on light accent (#D4D3CE)
        self.assertIn("color: #191919;", q_notion)

    def test_shape_presets_commit_correct_shape_kinds(self):
        from pathlib import Path
        from geoair.drawing import StrokeEngine
        from geoair.gestures import PenEvent
        from geoair.toolbar import SHAPE_PRESETS

        ui_text = (Path(__file__).resolve().parents[1] / "src" / "geoair" / "ui.py").read_text(encoding="utf-8")
        self.assertNotIn("drawing.shape_kind", ui_text)

        drawing = StrokeEngine()
        drawing.tool = "shape"
        for idx, (kind, _label) in enumerate(SHAPE_PRESETS):
            drawing.shape = kind
            t0 = (idx + 1) * 1_000_000
            drawing.handle(PenEvent("begin", t0, (100.0, 100.0), None), 0.28)
            drawing.handle(PenEvent("point", t0 + 10_000, (240.0, 220.0), None), 0.28)
            drawing.handle(PenEvent("end", t0 + 20_000, (240.0, 220.0), None), 0.28)
            self.assertIsNotNone(drawing.strokes[-1].shape)
            self.assertEqual(drawing.strokes[-1].shape, kind)

    def test_area_and_stroke_eraser_modes_with_undo(self):
        from geoair.drawing import StrokeEngine
        from geoair.gestures import PenEvent

        eng = StrokeEngine()
        eng.tool = "pen"
        # Draw a long horizontal stroke from x=50 to x=350
        eng.handle(PenEvent("begin", 1_000, (50.0, 200.0), None), 0.28)
        for i in range(1, 31):
            eng.handle(PenEvent("point", 1_000 + i * 100, (50.0 + i * 10.0, 200.0), None), 0.28)
        eng.handle(PenEvent("end", 5_000, (350.0, 200.0), None), 0.28)
        self.assertEqual(len(eng.strokes), 1)

        # Area eraser through the middle (x=200) should split into 2 surviving fragments
        eng.tool = "eraser"
        eng.eraser_mode = "area"
        eng.eraser_radius = 20
        eng.handle(PenEvent("begin", 6_000, (200.0, 190.0), None), 0.28)
        eng.handle(PenEvent("point", 6_500, (200.0, 210.0), None), 0.28)
        eng.handle(PenEvent("end", 7_000, (200.0, 210.0), None), 0.28)
        self.assertEqual(len(eng.strokes), 2)

        # Undo should restore the single original stroke cleanly
        self.assertTrue(eng.undo())
        self.assertEqual(len(eng.strokes), 1)

        # Stroke eraser through the middle should remove the entire stroke
        eng.eraser_mode = "stroke"
        eng.handle(PenEvent("begin", 8_000, (200.0, 190.0), None), 0.28)
        eng.handle(PenEvent("point", 8_500, (200.0, 210.0), None), 0.28)
        eng.handle(PenEvent("end", 9_000, (200.0, 210.0), None), 0.28)
        self.assertEqual(len(eng.strokes), 0)

    def test_mainwindow_init_never_reads_uninitialized_attributes(self):
        import ast
        from pathlib import Path

        ui_src = (Path(__file__).resolve().parents[1] / "src/geoair/ui.py").read_text(encoding="utf-8")
        tree = ast.parse(ui_src)
        mw = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MainWindow")
        methods = {n.name: n for n in mw.body if isinstance(n, ast.FunctionDef)}
        init_fn = methods["__init__"]

        assigned = {}
        for node in ast.walk(init_fn):
            if isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
                        assigned.setdefault(t.attr, node.lineno)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Attribute) and isinstance(node.target.value, ast.Name) and node.target.value.id == "self":
                assigned.setdefault(node.target.attr, node.lineno)

        def direct_calls(node):
            if isinstance(node, ast.Lambda):
                return
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == "self":
                if node.func.attr in methods:
                    yield (node.lineno, node.func.attr)
            for child in ast.iter_child_nodes(node):
                yield from direct_calls(child)

        def attrs_read(fn):
            reads = []
            def walk(n):
                if isinstance(n, ast.Lambda):
                    return
                if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "self" and isinstance(n.ctx, ast.Load):
                    if n.attr not in methods:
                        reads.append((n.lineno, n.attr))
                for c in ast.iter_child_nodes(n):
                    walk(c)
            walk(fn)
            return reads

        violations = []
        for call_line, mname in direct_calls(init_fn):
            for rline, attr in attrs_read(methods[mname]):
                if attr in assigned and assigned[attr] > call_line:
                    violations.append(f"self.{mname}()@L{call_line} reads self.{attr}@L{rline} (assigned@L{assigned[attr]})")
        self.assertEqual(violations, [], f"Early attribute reads in MainWindow.__init__: {violations}")

    def test_belge_unit_circle_angles_and_page_drawer_fixes(self):
        import ast
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        ui_text = (root / "src/geoair/ui.py").read_text(encoding="utf-8")
        pages_text = (root / "src/geoair/pages.py").read_text(encoding="utf-8")
        raster_tree = ast.parse((root / "src/geoair/raster.py").read_text(encoding="utf-8"))
        draw_guides_fn = next(n for n in raster_tree.body if isinstance(n, ast.FunctionDef) and n.name == "draw_guides")
        dg_args = [a.arg for a in draw_guides_fn.args.args]

        self.assertIn('_make_dock_tool("Belge"', ui_text)
        self.assertIn("ScrollBarAlwaysOff", ui_text)
        self.assertIn("ElideRight", ui_text)
        self.assertIn("self.btn_export_pdf.hide()", ui_text)
        self.assertIn("self._pop_uc_angles_check", ui_text)
        self.assertIn("pen=pen_for(", pages_text)
        self.assertIn("show_unit_circle_angles", dg_args)

    def test_serbest_mode_includes_text_tool_and_hides_page_drawer(self):
        from pathlib import Path
        ui_text = (Path(__file__).resolve().parents[1] / "src/geoair/ui.py").read_text(encoding="utf-8")
        self.assertIn('("pen", "eraser", "shape", "text", "select", "laser")', ui_text)
        self.assertIn('if hasattr(self, "ders_rainbow_btn"):', ui_text)

    def test_hidpi_antialiasing_and_notion_karanlik_label(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        ui_text = (root / "src/geoair/ui.py").read_text(encoding="utf-8")
        icons_text = (root / "src/geoair/icons.py").read_text(encoding="utf-8")
        pages_text = (root / "src/geoair/pages.py").read_text(encoding="utf-8")
        self.assertIn('"notion_dark": "Notion Karanlık"', ui_text)
        self.assertIn('DEFAULT_UI_THEME: str = "goodnotes_light"', ui_text)
        self.assertIn("class ColorSwatchButton", ui_text)
        self.assertIn("PassThrough", ui_text)
        self.assertIn("PreferAntialias", ui_text)
        self.assertIn("setDevicePixelRatio(dpr)", icons_text)
        self.assertIn("setDevicePixelRatio(dpr)", pages_text)
