"""Annotation shapes. All geometry is in screenshot (physical) pixels."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Sequence, Tuple

import cairo

Point = Tuple[float, float]


@dataclass(frozen=True)
class Color:
    r: float
    g: float
    b: float
    a: float = 1.0

    @staticmethod
    def from_hex(value: str) -> "Color":
        value = value.strip().lstrip("#")
        if len(value) == 3:
            value = "".join(ch * 2 for ch in value)
        try:
            r = int(value[0:2], 16) / 255.0
            g = int(value[2:4], 16) / 255.0
            b = int(value[4:6], 16) / 255.0
            a = int(value[6:8], 16) / 255.0 if len(value) >= 8 else 1.0
        except ValueError:
            return Color(0.9, 0.22, 0.21)
        return Color(r, g, b, a)

    def to_hex(self) -> str:
        return "#%02x%02x%02x" % (round(self.r * 255), round(self.g * 255), round(self.b * 255))


PRESET_COLORS: List[str] = [
    "#e53935",
    "#fb8c00",
    "#fdd835",
    "#43a047",
    "#00acc1",
    "#1e88e5",
    "#8e24aa",
    "#d81b60",
    "#ffffff",
    "#9e9e9e",
    "#424242",
    "#000000",
]

MARKER_ALPHA = 0.35


def snap_45(start: Point, end: Point) -> Point:
    """Snap ``end`` so the line from ``start`` is a multiple of 45 degrees."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    if length == 0:
        return end
    angle = round(math.atan2(dy, dx) / (math.pi / 4)) * (math.pi / 4)
    return start[0] + length * math.cos(angle), start[1] + length * math.sin(angle)


def snap_square(start: Point, end: Point) -> Point:
    dx, dy = end[0] - start[0], end[1] - start[1]
    size = max(abs(dx), abs(dy))
    return start[0] + math.copysign(size, dx or 1.0), start[1] + math.copysign(size, dy or 1.0)


class Shape:
    def draw(self, cr: cairo.Context) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def translate(self, dx: float, dy: float) -> None:  # pragma: no cover - interface
        raise NotImplementedError


def _set_color(cr: cairo.Context, color: Color) -> None:
    cr.set_source_rgba(color.r, color.g, color.b, color.a)


def _stroke_path(cr: cairo.Context, points: Sequence[Point], width: float, cap, join) -> None:
    cr.set_line_width(width)
    cr.set_line_cap(cap)
    cr.set_line_join(join)
    cr.move_to(*points[0])
    for p in points[1:]:
        cr.line_to(*p)
    cr.stroke()


@dataclass
class PenShape(Shape):
    points: List[Point]
    color: Color
    width: float

    def draw(self, cr: cairo.Context) -> None:
        if not self.points:
            return
        cr.save()
        _set_color(cr, self.color)
        if len(self.points) == 1:
            cr.arc(self.points[0][0], self.points[0][1], self.width / 2, 0, 2 * math.pi)
            cr.fill()
        else:
            _stroke_path(cr, self.points, self.width, cairo.LINE_CAP_ROUND, cairo.LINE_JOIN_ROUND)
        cr.restore()

    def translate(self, dx: float, dy: float) -> None:
        self.points = [(x + dx, y + dy) for x, y in self.points]


@dataclass
class LineShape(Shape):
    start: Point
    end: Point
    color: Color
    width: float

    def draw(self, cr: cairo.Context) -> None:
        cr.save()
        _set_color(cr, self.color)
        _stroke_path(cr, [self.start, self.end], self.width, cairo.LINE_CAP_ROUND, cairo.LINE_JOIN_ROUND)
        cr.restore()

    def translate(self, dx: float, dy: float) -> None:
        self.start = (self.start[0] + dx, self.start[1] + dy)
        self.end = (self.end[0] + dx, self.end[1] + dy)


@dataclass
class ArrowShape(Shape):
    start: Point
    end: Point
    color: Color
    width: float

    def draw(self, cr: cairo.Context) -> None:
        sx, sy = self.start
        ex, ey = self.end
        length = math.hypot(ex - sx, ey - sy)
        if length < 1e-6:
            return
        head_len = min(max(14.0, self.width * 4.5), length)
        angle = math.atan2(ey - sy, ex - sx)
        spread = math.radians(28)
        # Shaft stops inside the head so the tip stays sharp.
        base_x = ex - math.cos(angle) * head_len * 0.8
        base_y = ey - math.sin(angle) * head_len * 0.8
        cr.save()
        _set_color(cr, self.color)
        _stroke_path(cr, [(sx, sy), (base_x, base_y)], self.width, cairo.LINE_CAP_ROUND, cairo.LINE_JOIN_ROUND)
        cr.move_to(ex, ey)
        cr.line_to(ex - head_len * math.cos(angle - spread), ey - head_len * math.sin(angle - spread))
        cr.line_to(ex - head_len * math.cos(angle + spread), ey - head_len * math.sin(angle + spread))
        cr.close_path()
        cr.fill()
        cr.restore()

    def translate(self, dx: float, dy: float) -> None:
        self.start = (self.start[0] + dx, self.start[1] + dy)
        self.end = (self.end[0] + dx, self.end[1] + dy)


@dataclass
class RectShape(Shape):
    x: float
    y: float
    w: float
    h: float
    color: Color
    width: float

    @staticmethod
    def from_points(start: Point, end: Point, color: Color, width: float) -> "RectShape":
        return RectShape(
            min(start[0], end[0]),
            min(start[1], end[1]),
            abs(end[0] - start[0]),
            abs(end[1] - start[1]),
            color,
            width,
        )

    def draw(self, cr: cairo.Context) -> None:
        cr.save()
        _set_color(cr, self.color)
        cr.set_line_width(self.width)
        cr.set_line_join(cairo.LINE_JOIN_MITER)
        cr.rectangle(self.x, self.y, self.w, self.h)
        cr.stroke()
        cr.restore()

    def translate(self, dx: float, dy: float) -> None:
        self.x += dx
        self.y += dy


@dataclass
class MarkerShape(Shape):
    points: List[Point]
    color: Color
    width: float

    @property
    def effective_width(self) -> float:
        return max(16.0, self.width * 5.0)

    def draw(self, cr: cairo.Context) -> None:
        if not self.points:
            return
        cr.save()
        cr.push_group()
        cr.set_source_rgba(self.color.r, self.color.g, self.color.b, 1.0)
        pts = self.points if len(self.points) > 1 else [self.points[0], self.points[0]]
        _stroke_path(cr, pts, self.effective_width, cairo.LINE_CAP_SQUARE, cairo.LINE_JOIN_ROUND)
        cr.pop_group_to_source()
        cr.paint_with_alpha(MARKER_ALPHA)
        cr.restore()

    def translate(self, dx: float, dy: float) -> None:
        self.points = [(x + dx, y + dy) for x, y in self.points]


@dataclass
class TextShape(Shape):
    x: float
    y: float
    text: str
    color: Color
    font_size: float
    font_family: str = "Sans"

    def _layout(self, cr: cairo.Context):
        import gi

        gi.require_version("Pango", "1.0")
        gi.require_version("PangoCairo", "1.0")
        from gi.repository import Pango, PangoCairo

        layout = PangoCairo.create_layout(cr)
        desc = Pango.FontDescription.new()
        desc.set_family(self.font_family)
        desc.set_weight(Pango.Weight.BOLD)
        desc.set_absolute_size(self.font_size * Pango.SCALE)
        layout.set_font_description(desc)
        layout.set_text(self.text, -1)
        return layout, PangoCairo

    def draw(self, cr: cairo.Context) -> None:
        if not self.text:
            return
        cr.save()
        layout, pangocairo = self._layout(cr)
        luminance = 0.299 * self.color.r + 0.587 * self.color.g + 0.114 * self.color.b
        shadow = (0, 0, 0, 0.55) if luminance > 0.45 else (1, 1, 1, 0.55)
        offset = max(1.0, self.font_size / 16.0)
        cr.move_to(self.x + offset, self.y + offset)
        cr.set_source_rgba(*shadow)
        pangocairo.show_layout(cr, layout)
        cr.move_to(self.x, self.y)
        _set_color(cr, self.color)
        pangocairo.show_layout(cr, layout)
        cr.restore()

    def translate(self, dx: float, dy: float) -> None:
        self.x += dx
        self.y += dy
