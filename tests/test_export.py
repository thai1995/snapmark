import io
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import cairo

import _setup  # noqa: F401
from snapmark.export import (
    generate_unique_path,
    render_selection,
    save_surface,
    surface_to_png_bytes,
    surface_to_texture,
)
from snapmark.selection import Rect
from snapmark.shapes import Color, RectShape


def gradient_surface(w=200, h=100):
    """Left half green, right half blue, so crops are easy to verify."""
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    cr = cairo.Context(s)
    cr.set_source_rgb(0, 1, 0)
    cr.rectangle(0, 0, w / 2, h)
    cr.fill()
    cr.set_source_rgb(0, 0, 1)
    cr.rectangle(w / 2, 0, w / 2, h)
    cr.fill()
    s.flush()
    return s


def px(surface, x, y):
    stride = surface.get_stride()
    data = bytes(surface.get_data())
    o = y * stride + x * 4
    return tuple(data[o : o + 4])  # b, g, r, a


class RenderSelectionTests(unittest.TestCase):
    def test_crop_has_exact_physical_size_and_content(self):
        out = render_selection(gradient_surface(), Rect(90, 10, 40, 30), [])
        self.assertEqual((out.get_width(), out.get_height()), (40, 30))
        self.assertEqual(px(out, 5, 5), (0, 255, 0, 255))  # still left half (x=95)
        self.assertEqual(px(out, 30, 5), (255, 0, 0, 255))  # right half (x=120)

    def test_shapes_are_drawn_in_image_coordinates(self):
        shape = RectShape(100, 20, 30, 30, Color(1, 0, 0), 4)
        out = render_selection(gradient_surface(), Rect(90, 10, 60, 60), [shape])
        # Shape corner (100, 20) maps to (10, 10) in the crop.
        self.assertEqual(px(out, 10, 20), (0, 0, 255, 255))

    def test_rect_is_clamped_to_source(self):
        out = render_selection(gradient_surface(), Rect(150, 50, 500, 500), [])
        self.assertEqual((out.get_width(), out.get_height()), (50, 50))


class SaveTests(unittest.TestCase):
    def test_png_roundtrip_keeps_size_and_pixels(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = save_surface(gradient_surface(), Path(tmp) / "sub" / "a.png", "png")
            self.assertTrue(path.exists())
            loaded = cairo.ImageSurface.create_from_png(str(path))
            self.assertEqual((loaded.get_width(), loaded.get_height()), (200, 100))
            self.assertEqual(px(loaded, 10, 10), (0, 255, 0, 255))

    def test_jpeg_has_magic_size_and_quality_matters(self):
        import gi

        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf

        noisy = cairo.ImageSurface(cairo.FORMAT_ARGB32, 120, 120)
        data = noisy.get_data()
        for i in range(0, len(data), 4):
            v = (i * 7919) % 256
            data[i : i + 4] = bytes((v, (v * 3) % 256, (v * 5) % 256, 255))
        noisy.mark_dirty()
        with tempfile.TemporaryDirectory() as tmp:
            low = save_surface(noisy, Path(tmp) / "low.jpg", "jpg", 15)
            high = save_surface(noisy, Path(tmp) / "high.jpg", "jpeg", 95)
            self.assertEqual(low.read_bytes()[:3], b"\xff\xd8\xff")
            self.assertGreater(high.stat().st_size, low.stat().st_size)
            pixbuf = GdkPixbuf.Pixbuf.new_from_file(str(high))
            self.assertEqual((pixbuf.get_width(), pixbuf.get_height()), (120, 120))

    def test_png_bytes_are_a_png(self):
        self.assertEqual(surface_to_png_bytes(gradient_surface())[:8], b"\x89PNG\r\n\x1a\n")

    def test_texture_dimensions(self):
        try:
            texture = surface_to_texture(gradient_surface())
        except Exception as exc:  # no GDK available
            self.skipTest(str(exc))
        self.assertEqual((texture.get_width(), texture.get_height()), (200, 100))


class UniquePathTests(unittest.TestCase):
    def test_pattern_and_extension(self):
        now = datetime(2026, 11, 26, 20, 30, 15)
        with tempfile.TemporaryDirectory() as tmp:
            p = generate_unique_path(tmp, "Screenshot_%Y-%m-%d_%H-%M-%S", "png", now)
            self.assertEqual(p.name, "Screenshot_2026-11-26_20-30-15.png")
            p = generate_unique_path(tmp, "Shot_%H%M", "JPEG", now)
            self.assertEqual(p.name, "Shot_2030.jpg")

    def test_collisions_get_suffix(self):
        now = datetime(2026, 1, 2, 3, 4, 5)
        with tempfile.TemporaryDirectory() as tmp:
            first = generate_unique_path(tmp, "s", "png", now)
            first.write_bytes(b"x")
            second = generate_unique_path(tmp, "s", "png", now)
            second.write_bytes(b"x")
            third = generate_unique_path(tmp, "s", "png", now)
            self.assertEqual([first.name, second.name, third.name], ["s.png", "s_1.png", "s_2.png"])

    def test_path_separator_in_pattern_is_neutralized(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = generate_unique_path(tmp, "a/b", "png", datetime(2026, 1, 1))
            self.assertEqual(p.parent, Path(tmp))


if __name__ == "__main__":
    unittest.main()
