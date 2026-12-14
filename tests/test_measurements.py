import unittest

from geoair.measurements import compute_shape_measurements


class GeometryMeasurementTests(unittest.TestCase):
    def test_line_length_and_angle(self):
        # Horizontal line of length 128 px -> 2.0 br, 0°
        tags = compute_shape_measurements("line", (100.0, 200.0), (228.0, 200.0), px_per_unit=64.0)
        self.assertEqual(len(tags), 1)
        self.assertIn("2.0 br", tags[0].text)
        self.assertIn("0°", tags[0].text)

        # 45-degree diagonal
        tags45 = compute_shape_measurements("arrow", (100.0, 200.0), (200.0, 100.0), px_per_unit=64.0)
        self.assertEqual(len(tags45), 1)
        self.assertIn("45°", tags45[0].text)

    def test_rectangle_dimensions(self):
        tags = compute_shape_measurements("rect", (100.0, 100.0), (356.0, 228.0), px_per_unit=64.0)
        texts = [t.text for t in tags]
        self.assertIn("4.0 br", texts)
        self.assertIn("2.0 br", texts)

    def test_circle_radius_and_ellipse_axes(self):
        circle_tags = compute_shape_measurements("ellipse", (100.0, 100.0), (228.0, 228.0), px_per_unit=64.0)
        self.assertEqual(len(circle_tags), 1)
        self.assertIn("r = 1.0 br", circle_tags[0].text)

        ellipse_tags = compute_shape_measurements("ellipse", (100.0, 100.0), (356.0, 228.0), px_per_unit=64.0)
        self.assertEqual(len(ellipse_tags), 1)
        self.assertIn("a=2.0", ellipse_tags[0].text)
        self.assertIn("b=1.0", ellipse_tags[0].text)

    def test_right_triangle_angles_sum_to_180(self):
        # 3-4-5 right triangle scaled by 64px (legs 192px and 256px)
        verts = [(100.0, 100.0), (100.0, 356.0), (292.0, 356.0)]
        tags = compute_shape_measurements("triangle", verts[0], verts[-1], verts, px_per_unit=64.0)
        angle_tags = [t for t in tags if t.kind == "angle"]
        length_tags = [t for t in tags if t.kind == "length"]
        self.assertEqual(len(angle_tags), 3)
        self.assertEqual(len(length_tags), 3)
        angle_vals = [int(t.text.rstrip("°")) for t in angle_tags]
        self.assertEqual(sum(angle_vals), 180)
        self.assertIn(90, angle_vals)
        length_texts = {t.text for t in length_tags}
        self.assertEqual(length_texts, {"3.0 br", "4.0 br", "5.0 br"})


if __name__ == "__main__":
    unittest.main()
