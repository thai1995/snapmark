import unittest

import _setup  # noqa: F401
from snapmark.history import History


class HistoryTests(unittest.TestCase):
    def test_push_undo_redo(self):
        h = History()
        self.assertFalse(h.can_undo or h.can_redo)
        h.push("a")
        h.push("b")
        self.assertEqual(h.items, ("a", "b"))
        self.assertEqual(h.undo(), "b")
        self.assertEqual(h.items, ("a",))
        self.assertTrue(h.can_redo)
        self.assertEqual(h.redo(), "b")
        self.assertEqual(h.items, ("a", "b"))

    def test_push_after_undo_drops_redo_branch(self):
        h = History()
        h.push("a")
        h.push("b")
        h.undo()
        h.push("c")
        self.assertEqual(h.items, ("a", "c"))
        self.assertFalse(h.can_redo)
        self.assertIsNone(h.redo())

    def test_undo_on_empty_is_none(self):
        self.assertIsNone(History().undo())

    def test_callback_and_clear(self):
        calls = []
        h = History(on_change=lambda: calls.append(1))
        h.push("a")
        h.undo()
        h.redo()
        h.clear()
        self.assertEqual(len(calls), 4)
        self.assertEqual(h.items, ())

    def test_items_is_a_snapshot(self):
        h = History()
        h.push("a")
        snapshot = h.items
        h.push("b")
        self.assertEqual(snapshot, ("a",))

    def test_translate_all_moves_active_and_redo_shapes(self):
        from snapmark.shapes import Color, RectShape

        r1 = RectShape(10, 20, 30, 40, Color(1, 0, 0), 2)
        r2 = RectShape(50, 60, 10, 10, Color(0, 1, 0), 2)
        h = History()
        h.push(r1)
        h.push(r2)
        h.undo()
        h.translate_all(15, -10)
        self.assertEqual((r1.x, r1.y), (25, 10))
        restored = h.redo()
        self.assertIs(restored, r2)
        self.assertEqual((r2.x, r2.y), (65, 50))


if __name__ == "__main__":
    unittest.main()
