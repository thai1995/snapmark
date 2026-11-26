"""Pure selection geometry (no GTK required)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Dict, Optional, Tuple


class Handle(Enum):
    NONE = "none"
    MOVE = "move"
    NW = "nw"
    N = "n"
    NE = "ne"
    E = "e"
    SE = "se"
    S = "s"
    SW = "sw"
    W = "w"


_MOVES_LEFT = {Handle.NW, Handle.W, Handle.SW}
_MOVES_RIGHT = {Handle.NE, Handle.E, Handle.SE}
_MOVES_TOP = {Handle.NW, Handle.N, Handle.NE}
_MOVES_BOTTOM = {Handle.SW, Handle.S, Handle.SE}


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float

    @property
    def left(self) -> float:
        return self.x

    @property
    def top(self) -> float:
        return self.y

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def is_empty(self) -> bool:
        return self.w <= 0 or self.h <= 0

    @staticmethod
    def from_points(x1: float, y1: float, x2: float, y2: float) -> "Rect":
        return Rect(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1))

    @staticmethod
    def from_edges(left: float, top: float, right: float, bottom: float) -> "Rect":
        return Rect(left, top, right - left, bottom - top)

    def clamped(self, bounds_w: float, bounds_h: float) -> "Rect":
        left = max(0.0, min(self.left, bounds_w))
        top = max(0.0, min(self.top, bounds_h))
        right = max(0.0, min(self.right, bounds_w))
        bottom = max(0.0, min(self.bottom, bounds_h))
        return Rect.from_edges(left, top, right, bottom)

    def translated(self, dx: float, dy: float, bounds_w: float, bounds_h: float) -> "Rect":
        """Move while keeping the size, stopping at the bounds."""
        nx = max(0.0, min(self.x + dx, bounds_w - self.w))
        ny = max(0.0, min(self.y + dy, bounds_h - self.h))
        return Rect(nx, ny, self.w, self.h)

    def resized(
        self,
        handle: Handle,
        dx: float,
        dy: float,
        bounds_w: float,
        bounds_h: float,
        min_size: float = 4.0,
    ) -> "Rect":
        if handle == Handle.MOVE:
            return self.translated(dx, dy, bounds_w, bounds_h)
        if handle == Handle.NONE:
            return self
        left, top, right, bottom = self.left, self.top, self.right, self.bottom
        if handle in _MOVES_LEFT:
            left = max(0.0, min(left + dx, right - min_size))
        if handle in _MOVES_RIGHT:
            right = min(bounds_w, max(right + dx, left + min_size))
        if handle in _MOVES_TOP:
            top = max(0.0, min(top + dy, bottom - min_size))
        if handle in _MOVES_BOTTOM:
            bottom = min(bounds_h, max(bottom + dy, top + min_size))
        return Rect.from_edges(left, top, right, bottom)

    def contains(self, px: float, py: float) -> bool:
        return self.left <= px <= self.right and self.top <= py <= self.bottom

    def as_int_tuple(self) -> Tuple[int, int, int, int]:
        """Integer (x, y, w, h) for cropping; always at least 1x1."""
        left = int(math.floor(self.left + 0.5))
        top = int(math.floor(self.top + 0.5))
        right = int(math.floor(self.right + 0.5))
        bottom = int(math.floor(self.bottom + 0.5))
        return left, top, max(1, right - left), max(1, bottom - top)

    def handle_positions(self) -> Dict[Handle, Tuple[float, float]]:
        cx = self.x + self.w / 2
        cy = self.y + self.h / 2
        return {
            Handle.NW: (self.left, self.top),
            Handle.N: (cx, self.top),
            Handle.NE: (self.right, self.top),
            Handle.E: (self.right, cy),
            Handle.SE: (self.right, self.bottom),
            Handle.S: (cx, self.bottom),
            Handle.SW: (self.left, self.bottom),
            Handle.W: (self.left, cy),
        }


def hit_test(rect: Optional[Rect], px: float, py: float, radius: float = 8.0) -> Handle:
    """Which handle (or the body) of ``rect`` lies under the point."""
    if rect is None:
        return Handle.NONE
    best = Handle.NONE
    best_dist = radius + 1e-9
    for handle, (hx, hy) in rect.handle_positions().items():
        dist = math.hypot(px - hx, py - hy)
        if dist <= best_dist:
            best, best_dist = handle, dist
    if best != Handle.NONE:
        return best
    # Edges (outside the handle squares) also resize.
    within_x = rect.left - radius <= px <= rect.right + radius
    within_y = rect.top - radius <= py <= rect.bottom + radius
    if within_x and abs(py - rect.top) <= radius:
        return Handle.N
    if within_x and abs(py - rect.bottom) <= radius:
        return Handle.S
    if within_y and abs(px - rect.left) <= radius:
        return Handle.W
    if within_y and abs(px - rect.right) <= radius:
        return Handle.E
    if rect.contains(px, py):
        return Handle.MOVE
    return Handle.NONE


class CoordMapper:
    """Converts between overlay (logical) and screenshot (physical) pixels."""

    def __init__(self, image_w: int, image_h: int, logical_w: float, logical_h: float):
        logical_w = logical_w if logical_w > 0 else float(image_w)
        logical_h = logical_h if logical_h > 0 else float(image_h)
        self.image_w = image_w
        self.image_h = image_h
        self.logical_w = logical_w
        self.logical_h = logical_h
        self.scale_x = image_w / logical_w
        self.scale_y = image_h / logical_h

    def to_image(self, lx: float, ly: float) -> Tuple[float, float]:
        return lx * self.scale_x, ly * self.scale_y

    def to_logical(self, ix: float, iy: float) -> Tuple[float, float]:
        return ix / self.scale_x, iy / self.scale_y

    def rect_to_logical(self, rect: Rect) -> Rect:
        return Rect(rect.x / self.scale_x, rect.y / self.scale_y, rect.w / self.scale_x, rect.h / self.scale_y)

    def rect_to_image(self, rect: Rect) -> Rect:
        return Rect(rect.x * self.scale_x, rect.y * self.scale_y, rect.w * self.scale_x, rect.h * self.scale_y)

    def dist_to_image(self, d: float) -> float:
        return d * self.scale_x
