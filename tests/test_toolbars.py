import itertools
import unittest

import _setup  # noqa: F401
from snapmark.selection import Rect
from snapmark.toolbars import compute_toolbar_positions

SCREEN = (1920.0, 1080.0)
H_SIZE = (200.0, 40.0)
V_SIZE = (40.0, 330.0)


def rects_overlap(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


class ToolbarPositionTests(unittest.TestCase):
    def positions(self, sel):
        return compute_toolbar_positions(sel, SCREEN[0], SCREEN[1], H_SIZE, V_SIZE)

    def assert_valid(self, sel):
        (hx, hy), (vx, vy) = self.positions(sel)
        h = (hx, hy, *H_SIZE)
        v = (vx, vy, *V_SIZE)
        for x, y, w, hh in (h, v):
            self.assertGreaterEqual(x, 8 - 1e-9, sel)
            self.assertGreaterEqual(y, 8 - 1e-9, sel)
            self.assertLessEqual(x + w, SCREEN[0] - 8 + 1e-9, sel)
            self.assertLessEqual(y + hh, SCREEN[1] - 8 + 1e-9, sel)
        self.assertFalse(rects_overlap(h, v), f"toolbars overlap for {sel}: {h} {v}")

    def test_centered_selection_default_placement(self):
        sel = Rect(400, 300, 600, 300)
        (hx, hy), (vx, vy) = self.positions(sel)
        self.assertAlmostEqual(hx, sel.right - H_SIZE[0])
        self.assertAlmostEqual(hy, sel.bottom + 8)
        self.assertAlmostEqual(vx, sel.right + 8)
        self.assertAlmostEqual(vy, sel.bottom - V_SIZE[1])
        self.assert_valid(sel)

    def test_bottom_edge_flips_horizontal_bar_inside_bottom_right(self):
        sel = Rect(400, 700, 600, 370)
        (hx, hy), (vx, vy) = self.positions(sel)
        self.assertGreaterEqual(hy, sel.top)
        self.assertLess(hy, sel.bottom)
        self.assertAlmostEqual(hx, sel.right - H_SIZE[0])
        self.assert_valid(sel)

    def test_right_edge_flips_vertical_bar_inside_bottom_right(self):
        sel = Rect(1300, 300, 610, 300)
        (hx, hy), (vx, vy) = self.positions(sel)
        self.assertGreaterEqual(vx, sel.left)
        self.assertLess(vx, sel.right)
        self.assertAlmostEqual(hy, sel.bottom + 8)
        self.assert_valid(sel)

    def test_full_screen_selection_stays_on_screen(self):
        self.assert_valid(Rect(0, 0, SCREEN[0], SCREEN[1]))

    def test_grid_of_selections_is_always_valid(self):
        xs = [0, 200, 900, 1500, 1800]
        ys = [0, 150, 500, 900, 1040]
        sizes = [(30, 30), (300, 200), (1000, 600), (1920, 1080)]
        for x, y, (w, h) in itertools.product(xs, ys, sizes):
            sel = Rect(x, y, w, h).clamped(*SCREEN)
            if sel.w < 1 or sel.h < 1:
                continue
            self.assert_valid(sel)


if __name__ == "__main__":
    unittest.main()
