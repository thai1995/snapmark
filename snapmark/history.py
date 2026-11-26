"""Undo / redo stack of annotation shapes."""

from __future__ import annotations

from typing import Callable, List, Optional, Tuple


class History:
    def __init__(self, on_change: Optional[Callable[[], None]] = None):
        self._items: List[object] = []
        self._redo: List[object] = []
        self.on_change = on_change

    def _changed(self) -> None:
        if self.on_change:
            self.on_change()

    @property
    def items(self) -> Tuple[object, ...]:
        return tuple(self._items)

    @property
    def can_undo(self) -> bool:
        return bool(self._items)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def push(self, shape: object) -> None:
        self._items.append(shape)
        self._redo.clear()
        self._changed()

    def undo(self) -> Optional[object]:
        if not self._items:
            return None
        shape = self._items.pop()
        self._redo.append(shape)
        self._changed()
        return shape

    def redo(self) -> Optional[object]:
        if not self._redo:
            return None
        shape = self._redo.pop()
        self._items.append(shape)
        self._changed()
        return shape

    def clear(self) -> None:
        self._items.clear()
        self._redo.clear()
        self._changed()

    def translate_all(self, dx: float, dy: float) -> None:
        """Translate all committed and redo shapes when the selection frame moves."""
        if dx == 0 and dy == 0:
            return
        for shape in self._items:
            shape.translate(dx, dy)
        for shape in self._redo:
            shape.translate(dx, dy)
