import ast
import math
import unittest
from pathlib import Path

from geoair.drawing import StrokeEngine
from geoair.math_engine import (
    MathCoordinateSystem,
    analyze_function_key_points,
    detect_parameters,
    parse_equation,
    parse_parametric_equation,
    sample_equation,
)


class ClassroomPackTests(unittest.TestCase):
    def setUp(self):
        self.coords = MathCoordinateSystem()

    def test_key_points_parabola_roots_vertex_and_y_intercept(self):
        parsed = parse_equation("x^2 - 2*x - 3")
        pts = analyze_function_key_points(parsed, self.coords)
        roots = [p for p in pts if p.kind == "root"]
        y_ints = [p for p in pts if p.kind == "y_intercept"]
        extrema = [p for p in pts if p.kind == "extrema"]

        root_xs = sorted(round(p.x, 2) for p in roots)
        self.assertEqual(root_xs, [-1.0, 3.0])
        self.assertEqual(len(y_ints), 1)
        self.assertAlmostEqual(y_ints[0].x, 0.0, places=2)
        self.assertAlmostEqual(y_ints[0].y, -3.0, places=2)
        self.assertEqual(len(extrema), 1)
        self.assertAlmostEqual(extrema[0].x, 1.0, places=1)
        self.assertAlmostEqual(extrema[0].y, -4.0, places=1)

    def test_key_points_linear_function(self):
        parsed = parse_equation("2*x + 2")
        pts = analyze_function_key_points(parsed, self.coords)
        roots = [p for p in pts if p.kind == "root"]
        y_ints = [p for p in pts if p.kind == "y_intercept"]
        extrema = [p for p in pts if p.kind == "extrema"]

        self.assertEqual(len(roots), 1)
        self.assertAlmostEqual(roots[0].x, -1.0, places=2)
        self.assertEqual(len(y_ints), 1)
        self.assertAlmostEqual(y_ints[0].y, 2.0, places=2)
        self.assertEqual(len(extrema), 0)

    def test_key_points_sine_wave(self):
        parsed = parse_equation("sin(x)")
        pts = analyze_function_key_points(parsed, self.coords)
        self.assertTrue(any(p.kind == "root" for p in pts))
        self.assertTrue(any(p.kind == "extrema" for p in pts))
        for p in pts:
            sx, sy = self.coords.math_to_board(p.x, p.y)
            self.assertTrue(0.0 <= sx <= 1280.0)
            self.assertTrue(0.0 <= sy <= 720.0)

    def test_detect_parameters_ignores_functions_and_constants(self):
        self.assertEqual(detect_parameters("x^2 - 4"), ())
        self.assertEqual(detect_parameters("sin(x) + cos(x) + abs(x) + exp(x)"), ())
        self.assertEqual(detect_parameters("a*x^2 + b"), ("a", "b"))
        self.assertEqual(detect_parameters("a*sin(b*x) + c"), ("a", "b", "c"))
        self.assertEqual(detect_parameters("k*x + m"), ("k", "m"))

    def test_parse_parametric_equation_evaluates_with_slider_values(self):
        parsed, used = parse_parametric_equation("a*x^2 + b", {"a": 2.0, "b": -3.0})
        self.assertEqual(used, ("a", "b"))
        self.assertAlmostEqual(float(parsed.expr.subs(parsed.variable, 0.0)), -3.0, places=5)
        self.assertAlmostEqual(float(parsed.expr.subs(parsed.variable, 2.0)), 5.0, places=5)
        branches = sample_equation(parsed, self.coords)
        self.assertTrue(len(branches) >= 1)

        parsed2, used2 = parse_parametric_equation("a*sin(b*x)", {"a": 3.0, "b": 2.0})
        self.assertEqual(used2, ("a", "b"))
        self.assertAlmostEqual(float(parsed2.expr.subs(parsed2.variable, math.pi / 4.0)), 3.0, places=5)

    def test_add_graph_strokes_with_key_points_and_silent_replace(self):
        engine = StrokeEngine()
        parsed1, _ = parse_parametric_equation("a*x^2 + b", {"a": 1.0, "b": -1.0})
        branches1 = sample_equation(parsed1, self.coords)
        kps1 = [
            (self.coords.math_to_board(p.x, p.y), p.label, p.kind)
            for p in analyze_function_key_points(parsed1, self.coords)
        ]

        added1 = engine.add_graph_strokes(
            branches1,
            label="f(x) = a·x² + b [a=1.0, b=-1.0]",
            label_point=(640.0, 360.0),
            color="#2563EB",
            width=4,
            time_ns=100,
            key_points=kps1,
        )
        self.assertTrue(any(s.shape == "keypoint" for s in added1))
        hist_len_after_add = len(engine.history)

        parsed2, _ = parse_parametric_equation("a*x^2 + b", {"a": 2.0, "b": -4.0})
        branches2 = sample_equation(parsed2, self.coords)
        kps2 = [
            (self.coords.math_to_board(p.x, p.y), p.label, p.kind)
            for p in analyze_function_key_points(parsed2, self.coords)
        ]
        old_uids = [s.uid for s in added1]

        added2 = engine.replace_strokes_silent(
            old_uids,
            branches2,
            label="f(x) = a·x² + b [a=2.0, b=-4.0]",
            label_point=(640.0, 360.0),
            color="#2563EB",
            width=4,
            time_ns=200,
            key_points=kps2,
        )
        self.assertTrue(len(added2) > 0)
        self.assertEqual(len(engine.history), hist_len_after_add)
        live_uids = {s.uid for s in engine.strokes}
        for old_u in old_uids:
            self.assertNotIn(old_u, live_uids)
        self.assertTrue(any(s.shape == "keypoint" for s in engine.strokes))

        # Single undo restores pre-plot state cleanly
        engine.undo()
        self.assertEqual(len(engine.strokes), 0)

    def test_new_guides_registered_in_raster_and_focus_modes_in_board(self):
        raster_src = Path(__file__).resolve().parents[1] / "src" / "geoair" / "raster.py"
        tree = ast.parse(raster_src.read_text(encoding="utf-8"))
        guide_order = None
        guide_labels = None
        for node in tree.body:
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                if node.target.id == "GUIDE_ORDER":
                    guide_order = ast.literal_eval(node.value)
                elif node.target.id == "GUIDE_LABELS":
                    guide_labels = ast.literal_eval(node.value)
        self.assertIsNotNone(guide_order)
        self.assertIsNotNone(guide_labels)
        for expected in ("none", "grid", "ruled", "dots", "axes", "isometric", "unit_circle"):
            self.assertIn(expected, guide_order)
            self.assertIn(expected, guide_labels)

        board_src = Path(__file__).resolve().parents[1] / "src" / "geoair" / "board.py"
        btree = ast.parse(board_src.read_text(encoding="utf-8"))
        focus_order = None
        for node in btree.body:
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == "FOCUS_OVERLAY_ORDER":
                focus_order = ast.literal_eval(node.value)
        self.assertEqual(focus_order, ("none", "curtain", "spotlight"))


if __name__ == "__main__":
    unittest.main()
