import math
import unittest

import cairo

import _setup  # noqa: F401
from snapmark.shapes import (
    ArrowShape,
    Color,
    LineShape,
    MarkerShape,
    PenShape,
    RectShape,
    TextShape,
    snap_45,
    snap_square,
)

RED = Color(1, 0, 0)


def blank(w=100, h=100, white=False):
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    if white:
        cr = cairo.Context(surface)
        cr.set_source_rgb(1, 1, 1)
        cr.paint()
    return surface


def render(shape, white=False, w=100, h=100):
    surface = blank(w, h, white)
    shape.draw(cairo.Context(surface))
    surface.flush()
    return surface


def px(surface, x, y):
    """(b, g, r, a) of a pixel."""
    stride = surface.get_stride()
    data = bytes(surface.get_data())
    o = y * stride + x * 4
    return tuple(data[o : o + 4])


class ColorTests(unittest.TestCase):
    def test_hex_roundtrip(self):
        self.assertEqual(Color.from_hex("#e53935").to_hex(), "#e53935")
        self.assertEqual(Color.from_hex("fff").to_hex(), "#ffffff")

    def test_invalid_hex_falls_back(self):
        self.assertEqual(Color.from_hex("#zzzzzz").a, 1.0)


class SnapTests(unittest.TestCase):
    def test_snap_45_horizontal_and_diagonal(self):
        x, y = snap_45((0, 0), (100, 10))
        self.assertAlmostEqual(y, 0, places=6)
        self.assertAlmostEqual(x, math.hypot(100, 10), places=6)
        x, y = snap_45((0, 0), (50, 60))
        self.assertAlmostEqual(x, y, places=6)

    def test_snap_square(self):
        x, y = snap_square((10, 10), (60, 30))
        self.assertEqual((x, y), (60, 60))
        x, y = snap_square((10, 10), (0, 50))
        self.assertEqual((x, y), (-30, 50))


class ShapeRenderTests(unittest.TestCase):
    def test_rect_outline_only(self):
        s = render(RectShape(10, 10, 50, 50, RED, 4))
        self.assertEqual(px(s, 10, 30)[3], 255)  # left edge
        self.assertEqual(px(s, 30, 10)[3], 255)  # top edge
        self.assertEqual(px(s, 30, 30)[3], 0)  # inside stays empty
        self.assertEqual(px(s, 80, 80)[3], 0)

    def test_line(self):
        s = render(LineShape((10, 50), (90, 50), RED, 6))
        self.assertEqual(px(s, 50, 50), (0, 0, 255, 255))
        self.assertEqual(px(s, 50, 30)[3], 0)

    def test_arrow_has_head_wider_than_shaft(self):
        s = render(ArrowShape((10, 50), (90, 50), RED, 4))
        self.assertEqual(px(s, 40, 50)[3], 255)  # shaft
        self.assertEqual(px(s, 40, 54)[3], 0)  # shaft is thin
        self.assertEqual(px(s, 80, 53)[3], 255)  # head is wide
        self.assertEqual(px(s, 80, 47)[3], 255)
        self.assertEqual(px(s, 95, 50)[3], 0)  # nothing past the tip

    def test_pen_stroke_and_single_point_dot(self):
        s = render(PenShape([(10, 10), (50, 50), (90, 10)], RED, 5))
        self.assertEqual(px(s, 30, 30)[3], 255)
        s = render(PenShape([(50, 50)], RED, 10))
        self.assertEqual(px(s, 50, 50)[3], 255)
        self.assertEqual(px(s, 60, 60)[3], 0)

    def test_marker_is_semi_transparent_and_uniform_on_overlap(self):
        shape = MarkerShape([(10, 50), (90, 50), (10, 50)], RED, 3)
        s = render(shape, white=True)
        blue_green = px(s, 50, 50)
        self.assertEqual(blue_green[2], 255)
        self.assertTrue(160 <= blue_green[1] <= 172, blue_green)
        self.assertEqual(px(s, 20, 50), blue_green)  # overlapping pass is not darker
        self.assertEqual(px(s, 50, 10), (255, 255, 255, 255))

    @unittest.skipUnless(_setup.HAS_GI_CAIRO, "python3-gi-cairo is not installed")
    def test_text_draws_pixels(self):
        s = render(TextShape(5, 5, "Hi", RED, 24))
        data = bytes(s.get_data())
        self.assertTrue(any(data[i + 3] for i in range(0, len(data), 4)))

    @unittest.skipUnless(_setup.HAS_GI_CAIRO, "python3-gi-cairo is not installed")
    def test_vietnamese_text_draws_pixels(self):
        s = render(TextShape(5, 5, "Việt Nam", RED, 24), w=200)
        self.assertTrue(any(bytes(s.get_data())))

    def test_empty_text_and_empty_pen_do_nothing(self):
        s = render(TextShape(5, 5, "", RED, 24))
        self.assertFalse(any(bytes(s.get_data())))
        s = render(PenShape([], RED, 5))
        self.assertFalse(any(bytes(s.get_data())))

    def test_translate_all_shapes(self):
        pen = PenShape([(10, 10), (20, 20)], RED, 4)
        line = LineShape((10, 10), (30, 10), RED, 4)
        arrow = ArrowShape((10, 10), (40, 10), RED, 4)
        rect = RectShape(10, 10, 20, 20, RED, 4)
        marker = MarkerShape([(10, 10), (30, 10)], RED, 3)
        text = TextShape(10, 10, "A", RED, 18)

        for shape in (pen, line, arrow, rect, marker, text):
            shape.translate(15, 25)

        self.assertEqual(pen.points, [(25, 35), (35, 45)])
        self.assertEqual((line.start, line.end), ((25, 35), (45, 35)))
        self.assertEqual((arrow.start, arrow.end), ((25, 35), (55, 35)))
        self.assertEqual((rect.x, rect.y, rect.w, rect.h), (25, 35, 20, 20))
        self.assertEqual(marker.points, [(25, 35), (45, 35)])
        self.assertEqual((text.x, text.y), (25, 35))

        s = render(rect)
        self.assertEqual(px(s, 10, 20)[3], 0)
        self.assertEqual(px(s, 25, 45)[3], 255)


if __name__ == "__main__":
    unittest.main()
