import unittest

from geoair.drawing import StrokeEngine
from geoair.math_engine.coords import MathCoordinateSystem
from geoair.math_engine.parser import EquationParseError, format_pretty_math, parse_equation
from geoair.math_engine.sampler import sample_equation


class GeoGebraMathTests(unittest.TestCase):
    def test_unicode_sqrt_parenthesized_and_bare(self):
        p1 = parse_equation("√(x + 3)")
        p2 = parse_equation("√x + 1")
        self.assertAlmostEqual(float(p1.expr.subs(p1.variable, 6)), 3.0, places=5)
        self.assertAlmostEqual(float(p2.expr.subs(p2.variable, 9)), 4.0, places=5)

    def test_log10_and_higher_superscripts(self):
        p1 = parse_equation("log10(x)")
        self.assertAlmostEqual(float(p1.expr.subs(p1.variable, 100)), 2.0, places=5)

        p2 = parse_equation("p(x) = x⁴ - 2x² + 1")
        self.assertAlmostEqual(float(p2.expr.subs(p2.variable, 2)), 9.0, places=5)

    def test_any_single_letter_function_lhs(self):
        for fn in ("f(x) = x^2", "g(x) = sin(x)", "h(x) = |x - 1|", "q(x) = 2x + 3"):
            parsed = parse_equation(fn)
            self.assertIsNotNone(parsed.expr)

        with self.assertRaises(EquationParseError):
            parse_equation("foo(x) = x^2")

    def test_format_pretty_math(self):
        self.assertEqual(format_pretty_math("x^2 - 4"), "x² − 4")
        self.assertEqual(format_pretty_math("2*sin(x) + pi"), "2·sin(x) + π")
        self.assertEqual(format_pretty_math("sqrt(x + 1)"), "√(x + 1)")
        self.assertEqual(format_pretty_math("log10(x)"), "log₁₀(x)")
        self.assertEqual(format_pretty_math("f(x) = -x^2 + 3"), "f(x) = −x² + 3")
        self.assertEqual(format_pretty_math("x^-2"), "x⁻²")
        self.assertEqual(format_pretty_math("x^(-2)"), "x^(−2)")

    def test_sample_geogebra_presets(self):
        coords = MathCoordinateSystem()
        for expr in ("x^2 - 4", "2*sin(x)", "√(x + 3)", "|x - 2|", "1/x", "x^3 - 3*x", "exp(0.5*x)", "ln(x + 2)"):
            parsed = parse_equation(expr)
            branches = sample_equation(parsed, coords)
            self.assertGreaterEqual(len(branches), 1, f"No branches for {expr}")

    def test_delete_strokes_by_uids_and_undo(self):
        engine = StrokeEngine()
        g1 = engine.add_graph_strokes(
            [[(100.0, 100.0), (200.0, 150.0), (300.0, 120.0)]],
            label="f(x) = x²",
            label_point=(120.0, 90.0),
            color="#2563EB",
            width=4,
            time_ns=1000,
        )
        g2 = engine.add_graph_strokes(
            [[(100.0, 200.0), (200.0, 250.0), (300.0, 220.0)]],
            label="g(x) = sin(x)",
            label_point=(120.0, 190.0),
            color="#DC2626",
            width=4,
            time_ns=2000,
        )
        self.assertEqual(len(engine.strokes), 2)

        removed_count = engine.delete_strokes_by_uids([s.uid for s in g1])
        self.assertEqual(removed_count, 1)
        self.assertEqual(len(engine.strokes), 1)
        self.assertEqual(engine.strokes[0].uid, g2[0].uid)

        # Undo restores g1 cleanly
        self.assertTrue(engine.undo())
        self.assertEqual(len(engine.strokes), 2)


    def test_recolor_strokes_by_uids(self):
        engine = StrokeEngine()
        g1 = engine.add_graph_strokes(
            [[(100.0, 100.0), (200.0, 150.0), (300.0, 120.0)]],
            label="f(x) = x²",
            label_point=(120.0, 90.0),
            color="#2563EB",
            width=4,
            time_ns=1000,
        )
        rev_before = engine.revision
        changed = engine.recolor_strokes_by_uids([s.uid for s in g1], "#DC2626")
        self.assertEqual(changed, 1)
        self.assertEqual(engine.strokes[0].color, "#DC2626")
        self.assertGreater(engine.revision, rev_before)

if __name__ == "__main__":
    unittest.main()
