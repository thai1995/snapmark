import unittest

import _setup  # noqa: F401
from snapmark.selection import CoordMapper, Handle, Rect, hit_test


class RectTests(unittest.TestCase):
    def test_from_points_normalizes_negative_drag(self):
        r = Rect.from_points(50, 40, 10, 20)
        self.assertEqual((r.x, r.y, r.w, r.h), (10, 20, 40, 20))

    def test_clamped(self):
        r = Rect(-10, -5, 200, 200).clamped(100, 80)
        self.assertEqual((r.x, r.y, r.w, r.h), (0, 0, 100, 80))

    def test_translated_keeps_size_and_stops_at_bounds(self):
        r = Rect(10, 10, 30, 20).translated(500, 500, 100, 80)
        self.assertEqual((r.w, r.h), (30, 20))
        self.assertEqual((r.right, r.bottom), (100, 80))
        r = Rect(10, 10, 30, 20).translated(-50, -50, 100, 80)
        self.assertEqual((r.x, r.y), (0, 0))

    def test_all_resize_handles(self):
        base = Rect(20, 20, 40, 40)
        cases = {
            Handle.W: (15, 20, 45, 40),
            Handle.E: (20, 20, 45, 40),
            Handle.N: (20, 15, 40, 45),
            Handle.S: (20, 20, 40, 45),
            Handle.NW: (15, 15, 45, 45),
            Handle.NE: (20, 15, 45, 45),
            Handle.SW: (15, 20, 45, 45),
            Handle.SE: (20, 20, 45, 45),
        }
        for handle, expected in cases.items():
            dx = {"W": -5, "NW": -5, "SW": -5, "E": 5, "NE": 5, "SE": 5}.get(handle.name, 0)
            dy = {"N": -5, "NW": -5, "NE": -5, "S": 5, "SW": 5, "SE": 5}.get(handle.name, 0)
            r = base.resized(handle, dx, dy, 200, 200)
            self.assertEqual((r.x, r.y, r.w, r.h), expected, handle)

    def test_resize_never_flips_inside_out(self):
        r = Rect(20, 20, 40, 40).resized(Handle.E, -500, 0, 200, 200, min_size=4)
        self.assertEqual((r.x, r.w), (20, 4))
        r = Rect(20, 20, 40, 40).resized(Handle.NW, 500, 500, 200, 200, min_size=4)
        self.assertEqual((r.right, r.bottom), (60, 60))
        self.assertEqual((r.w, r.h), (4, 4))

    def test_resize_clamped_to_bounds(self):
        r = Rect(20, 20, 40, 40).resized(Handle.SE, 500, 500, 100, 90)
        self.assertEqual((r.right, r.bottom), (100, 90))

    def test_as_int_tuple_is_at_least_one_pixel(self):
        self.assertEqual(Rect(10.4, 10.6, 0.1, 0.1).as_int_tuple()[2:], (1, 1))
        self.assertEqual(Rect(10.4, 10.6, 20.2, 5.0).as_int_tuple(), (10, 11, 21, 5))


class HitTestTests(unittest.TestCase):
    rect = Rect(100, 100, 200, 100)

    def test_none_without_rect(self):
        self.assertEqual(hit_test(None, 5, 5), Handle.NONE)

    def test_corners_and_midpoints(self):
        self.assertEqual(hit_test(self.rect, 100, 100), Handle.NW)
        self.assertEqual(hit_test(self.rect, 300, 100), Handle.NE)
        self.assertEqual(hit_test(self.rect, 300, 200), Handle.SE)
        self.assertEqual(hit_test(self.rect, 100, 200), Handle.SW)
        self.assertEqual(hit_test(self.rect, 200, 100), Handle.N)
        self.assertEqual(hit_test(self.rect, 200, 200), Handle.S)
        self.assertEqual(hit_test(self.rect, 100, 150), Handle.W)
        self.assertEqual(hit_test(self.rect, 300, 150), Handle.E)

    def test_edge_between_handles_resizes(self):
        self.assertEqual(hit_test(self.rect, 150, 101), Handle.N)
        self.assertEqual(hit_test(self.rect, 299, 120), Handle.E)

    def test_inside_moves_and_outside_is_none(self):
        self.assertEqual(hit_test(self.rect, 200, 150), Handle.MOVE)
        self.assertEqual(hit_test(self.rect, 20, 20), Handle.NONE)


class CoordMapperTests(unittest.TestCase):
    def test_scales(self):
        for image_w, image_h, logical_w, logical_h, scale in [
            (2560, 1440, 2560, 1440, 1.0),
            (2560, 1440, 2048, 1152, 1.25),
            (2880, 1620, 1920, 1080, 1.5),
            (3840, 2160, 1920, 1080, 2.0),
        ]:
            m = CoordMapper(image_w, image_h, logical_w, logical_h)
            self.assertAlmostEqual(m.scale_x, scale)
            self.assertAlmostEqual(m.scale_y, scale)
            ix, iy = m.to_image(100, 50)
            self.assertAlmostEqual(ix, 100 * scale)
            self.assertAlmostEqual(iy, 50 * scale)
            lx, ly = m.to_logical(ix, iy)
            self.assertAlmostEqual(lx, 100)
            self.assertAlmostEqual(ly, 50)

    def test_rect_roundtrip(self):
        m = CoordMapper(3840, 2160, 1920, 1080)
        r = Rect(10, 20, 30, 40)
        back = m.rect_to_logical(m.rect_to_image(r))
        self.assertEqual((back.x, back.y, back.w, back.h), (10, 20, 30, 40))

    def test_zero_logical_size_falls_back_to_image_size(self):
        m = CoordMapper(100, 50, 0, 0)
        self.assertEqual((m.scale_x, m.scale_y), (1.0, 1.0))


if __name__ == "__main__":
    unittest.main()
