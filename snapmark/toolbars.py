"""Floating toolbars of the capture overlay and their positioning logic."""

from __future__ import annotations

import math
from enum import Enum
from typing import Callable, Dict, Optional, Tuple

from .selection import Rect


class ToolType(Enum):
    NONE = "none"
    PEN = "pen"
    LINE = "line"
    ARROW = "arrow"
    RECT = "rect"
    MARKER = "marker"
    TEXT = "text"


Size = Tuple[float, float]
Pos = Tuple[float, float]


def _clamp(value: float, low: float, high: float) -> float:
    if high < low:
        return low
    return max(low, min(high, value))


def _overlaps(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def compute_toolbar_positions(
    sel: Rect,
    screen_w: float,
    screen_h: float,
    h_size: Size,
    v_size: Size,
    margin: float = 8.0,
    edge_pad: float = 8.0,
) -> Tuple[Pos, Pos]:
    """Positions for the horizontal action bar and the vertical annotation bar.

    Both toolbars stay anchored to the bottom-right corner of the selection.
    When the selection touches a screen edge, they flip inside at that same
    bottom-right corner instead of jumping to the opposite side, and never
    overlap each other.
    """
    h_w, h_h = h_size
    v_w, v_h = v_size

    # Horizontal bar (bottom-right, below selection or inside bottom edge).
    hx = _clamp(sel.right - h_w, edge_pad, screen_w - h_w - edge_pad)
    hy = sel.bottom + margin
    if hy + h_h > screen_h - edge_pad:
        hy = sel.bottom - h_h - margin
    hy = _clamp(hy, edge_pad, screen_h - h_h - edge_pad)

    # Vertical bar (bottom-right, right of selection or inside right edge).
    vx = sel.right + margin
    if vx + v_w > screen_w - edge_pad:
        vx = sel.right - v_w - margin
    vx = _clamp(vx, edge_pad, screen_w - v_w - edge_pad)
    vy = _clamp(sel.bottom - v_h, edge_pad, screen_h - v_h - edge_pad)

    h_rect = (hx, hy, h_w, h_h)
    if _overlaps(h_rect, (vx, vy, v_w, v_h)):
        # Keep both anchored to bottom-right without overlapping.
        up = hy - margin - v_h
        if up >= edge_pad:
            vy = up
        else:
            left_h = vx - margin - h_w
            if left_h >= edge_pad:
                hx = left_h
            else:
                vy = _clamp(hy + h_h + margin, edge_pad, screen_h - v_h - edge_pad)
    return (hx, hy), (vx, vy)


_CSS = """
.snapmark-toolbar {
  background: rgba(28, 28, 32, 0.92);
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 10px;
  padding: 3px;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.45);
}
.snapmark-toolbar > button,
.snapmark-toolbar > menubutton > button {
  min-width: 28px;
  min-height: 28px;
  padding: 2px;
  margin: 1px;
  color: #f2f2f5;
  background: transparent;
  border: none;
  box-shadow: none;
  border-radius: 6px;
}
.snapmark-toolbar > button:hover,
.snapmark-toolbar > menubutton > button:hover { background: rgba(255, 255, 255, 0.14); }
.snapmark-toolbar > button:checked,
.snapmark-toolbar > menubutton > button:checked { background: #3584e4; color: #ffffff; }
.snapmark-toolbar > button:disabled,
.snapmark-toolbar > menubutton > button:disabled { opacity: 0.35; }
.snapmark-toolbar > menubutton.snapmark-size-btn > button {
  background: rgba(255, 255, 255, 0.14);
  border: 1px solid rgba(255, 255, 255, 0.25);
  color: #ffffff;
}
.snapmark-toolbar > menubutton.snapmark-size-btn > button:hover {
  background: rgba(255, 255, 255, 0.24);
}
.snapmark-size-label { font-weight: bold; font-size: 11px; color: #ffffff; }
.snapmark-popover contents {
  background: rgba(34, 34, 40, 0.97);
  color: #f5f5f7;
  border: 1px solid rgba(255, 255, 255, 0.18);
  border-radius: 10px;
}
.snapmark-popover label { color: #f5f5f7; }
.snapmark-popover button {
  color: #f5f5f7;
  background: rgba(255, 255, 255, 0.10);
  border-radius: 6px;
}
.snapmark-popover button:hover { background: rgba(255, 255, 255, 0.20); }
.snapmark-popover entry {
  background: rgba(255, 255, 255, 0.12);
  color: #ffffff;
  border: 1px solid rgba(255, 255, 255, 0.28);
  border-radius: 6px;
  padding: 2px 6px;
  min-height: 26px;
  caret-color: #ffffff;
}
.snapmark-popover scale trough {
  background: rgba(255, 255, 255, 0.22);
  min-height: 5px;
  border-radius: 3px;
}
.snapmark-popover scale highlight { background: #3584e4; border-radius: 3px; }
.snapmark-popover scale slider {
  background: #ffffff;
  border: 1px solid rgba(0, 0, 0, 0.35);
  min-width: 16px;
  min-height: 16px;
  border-radius: 999px;
}
.snapmark-entry {
  background: rgba(255, 255, 255, 0.85);
  color: #111111;
  border: 1px dashed #3584e4;
  border-radius: 2px;
  padding: 2px;
  min-height: 0;
  outline: none;
  box-shadow: none;
}
.snapmark-hint {
  background: rgba(28, 28, 32, 0.85);
  color: #ffffff;
  border-radius: 999px;
  padding: 8px 18px;
}
"""

_css_loaded = False


def load_overlay_css() -> None:
    global _css_loaded
    if _css_loaded:
        return
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    from gi.repository import Gdk, Gtk

    display = Gdk.Display.get_default()
    if display is None:
        return
    provider = Gtk.CssProvider()
    provider.load_from_string(_CSS)
    Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    _css_loaded = True


def _draw_tool_icon(tool: ToolType, cr, w: float, h: float, rgba) -> None:
    """Small hand-drawn icons so we do not depend on icon-theme names."""
    cr.set_source_rgba(rgba.red, rgba.green, rgba.blue, rgba.alpha)
    cr.set_line_width(2)
    cr.set_line_cap(1)  # round
    cr.set_line_join(1)
    pad = 4
    x0, y0, x1, y1 = pad, pad, w - pad, h - pad
    if tool == ToolType.NONE:
        cr.move_to(x0 + 1.5, y0)
        cr.line_to(x0 + 1.5, y1 - 1.5)
        cr.line_to(x0 + 5.5, y1 - 5.0)
        cr.line_to(x0 + 8.5, y1)
        cr.line_to(x0 + 10.5, y1 - 1.0)
        cr.line_to(x0 + 7.5, y1 - 5.8)
        cr.line_to(x1 - 1.0, y1 - 5.8)
        cr.close_path()
        cr.fill()
    elif tool == ToolType.PEN:
        cr.move_to(x0, y1 - 2)
        cr.curve_to(x0 + 3, y0 + 2, x0 + 7, y1, x0 + 10, y0 + 6)
        cr.curve_to(x0 + 12, y0 + 2, x1 - 1, y0 + 4, x1, y0 + 2)
        cr.stroke()
    elif tool == ToolType.LINE:
        cr.move_to(x0, y1)
        cr.line_to(x1, y0)
        cr.stroke()
    elif tool == ToolType.ARROW:
        cr.move_to(x0, y1)
        cr.line_to(x1 - 1, y0 + 1)
        cr.stroke()
        cr.move_to(x1, y0)
        cr.line_to(x1 - 7, y0 + 1)
        cr.line_to(x1 - 1, y0 + 7)
        cr.close_path()
        cr.fill()
    elif tool == ToolType.RECT:
        cr.rectangle(x0 + 1, y0 + 2, (x1 - x0) - 2, (y1 - y0) - 4)
        cr.stroke()
    elif tool == ToolType.MARKER:
        cr.set_source_rgba(rgba.red, rgba.green, rgba.blue, rgba.alpha * 0.45)
        cr.rectangle(x0, y0 + 4, x1 - x0, (y1 - y0) - 8)
        cr.fill()
        cr.set_source_rgba(rgba.red, rgba.green, rgba.blue, rgba.alpha)
        cr.set_line_width(2)
        cr.move_to(x0, y1 - 1)
        cr.line_to(x1, y1 - 1)
        cr.stroke()
    elif tool == ToolType.TEXT:
        cr.move_to(x0 + 1, y0 + 1)
        cr.line_to(x1 - 1, y0 + 1)
        cr.move_to((x0 + x1) / 2, y0 + 1)
        cr.line_to((x0 + x1) / 2, y1)
        cr.stroke()


def make_tool_icon(tool: ToolType, size: int = 22):
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk

    area = Gtk.DrawingArea()
    area.set_content_width(size)
    area.set_content_height(size)

    def draw(widget, cr, w, h):
        _draw_tool_icon(tool, cr, w, h, widget.get_color())

    area.set_draw_func(draw)
    return area


def make_swatch(hex_color: str, size: int = 18, ring: bool = True):
    from .shapes import Color
    import math as _m

    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk

    area = Gtk.DrawingArea()
    area.set_content_width(size)
    area.set_content_height(size)
    state = {"color": Color.from_hex(hex_color)}

    def draw(_widget, cr, w, h):
        c = state["color"]
        radius = min(w, h) / 2 - 1.5
        cr.arc(w / 2, h / 2, radius, 0, 2 * _m.pi)
        cr.set_source_rgba(c.r, c.g, c.b, 1)
        cr.fill_preserve()
        if ring:
            cr.set_source_rgba(1, 1, 1, 0.7)
            cr.set_line_width(1.5)
            cr.stroke()
        else:
            cr.new_path()

    area.set_draw_func(draw)

    def set_color(value: str) -> None:
        state["color"] = Color.from_hex(value)
        area.queue_draw()

    area.set_color = set_color  # type: ignore[attr-defined]
    return area


class AnnotationToolbar:
    """Vertical toolbar: tools, colour, size, undo / redo."""

    def __init__(self, on_tool, on_color, on_size, on_undo, on_redo, color: str, size: int):
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("Gdk", "4.0")
        from gi.repository import Gdk, Gtk

        from .i18n import _
        from .shapes import PRESET_COLORS

        self._Gtk = Gtk
        self._Gdk = Gdk
        self.on_tool = on_tool
        self.on_color = on_color
        self.on_size = on_size
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.widget.add_css_class("snapmark-toolbar")
        self._syncing = False
        self._syncing_size = False
        self._syncing_entry = False
        self._tool_buttons: Dict[ToolType, "Gtk.ToggleButton"] = {}
        self._text_mode = False

        tooltips = {
            ToolType.NONE: _("Select / Move"),
            ToolType.PEN: _("Pen"),
            ToolType.LINE: _("Line"),
            ToolType.ARROW: _("Arrow"),
            ToolType.RECT: _("Rectangle"),
            ToolType.MARKER: _("Marker"),
            ToolType.TEXT: _("Text"),
        }
        for tool, tip in tooltips.items():
            btn = Gtk.ToggleButton()
            btn.set_child(make_tool_icon(tool))
            btn.set_tooltip_text(tip)
            btn.connect("toggled", self._on_tool_toggled, tool)
            self.widget.append(btn)
            self._tool_buttons[tool] = btn

        # Colour button + popover.
        self._swatch = make_swatch(color, 20)
        self._color_btn = Gtk.MenuButton()
        self._color_btn.set_child(self._swatch)
        self._color_btn.set_tooltip_text(_("Color"))
        self._color_btn.set_direction(Gtk.ArrowType.LEFT)
        pop = Gtk.Popover()
        pop.add_css_class("snapmark-popover")
        grid = Gtk.Grid(row_spacing=4, column_spacing=4, margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
        for i, hex_color in enumerate(PRESET_COLORS):
            b = Gtk.Button()
            b.add_css_class("flat")
            b.set_child(make_swatch(hex_color, 22))
            b.connect("clicked", self._on_preset_clicked, hex_color)
            grid.attach(b, i % 4, i // 4, 1, 1)
        custom = Gtk.Button(label=_("Custom color…"))
        custom.connect("clicked", self._on_custom_clicked)
        grid.attach(custom, 0, 3, 4, 1)
        pop.set_child(grid)
        self._color_pop = pop
        self._color_btn.set_popover(pop)
        self.widget.append(self._color_btn)

        # Size button + popover (1..100 slider + manual Entry, no +/- buttons).
        clamped_size = max(1, min(100, int(size)))
        self._size_label = Gtk.Label(label=str(clamped_size))
        self._size_label.set_width_chars(3)
        self._size_label.set_xalign(0.5)
        self._size_label.add_css_class("snapmark-size-label")
        self._size_btn = Gtk.MenuButton()
        self._size_btn.add_css_class("snapmark-size-btn")
        self._size_btn.set_child(self._size_label)
        self._size_btn.set_tooltip_text(_("Thickness / font size (mouse wheel)"))
        self._size_btn.set_direction(Gtk.ArrowType.LEFT)
        self._size_pop = Gtk.Popover()
        self._size_pop.add_css_class("snapmark-popover")
        self._size_pop.connect("closed", self._on_size_pop_closed)

        self._size_adj = Gtk.Adjustment(
            value=clamped_size, lower=1, upper=100, step_increment=1, page_increment=5, page_size=0
        )
        self._size_adj.connect("value-changed", self._on_size_adj_changed)

        size_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8, margin_bottom=8, margin_start=10, margin_end=10
        )
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        top_row.append(Gtk.Label(label=_("Size"), xalign=0, hexpand=True))
        self._size_entry = Gtk.Entry()
        self._size_entry.set_width_chars(3)
        self._size_entry.set_max_width_chars(4)
        self._size_entry.set_max_length(3)
        self._size_entry.set_alignment(0.5)
        self._size_entry.set_text(str(clamped_size))
        self._size_entry.connect("changed", self._on_size_entry_changed)
        self._size_entry.connect("activate", self._on_size_entry_activate)
        top_row.append(self._size_entry)

        self._size_scale = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self._size_adj)
        self._size_scale.set_digits(0)
        self._size_scale.set_draw_value(False)
        self._size_scale.set_hexpand(True)
        self._size_scale.set_size_request(180, -1)

        size_box.append(top_row)
        size_box.append(self._size_scale)
        self._size_pop.set_child(size_box)
        self._size_btn.set_popover(self._size_pop)
        self.widget.append(self._size_btn)

        self._undo = Gtk.Button.new_from_icon_name("edit-undo-symbolic")
        self._undo.set_tooltip_text(_("Undo (Ctrl+Z)"))
        self._undo.connect("clicked", lambda *_a: on_undo())
        self._redo = Gtk.Button.new_from_icon_name("edit-redo-symbolic")
        self._redo.set_tooltip_text(_("Redo (Ctrl+Shift+Z)"))
        self._redo.connect("clicked", lambda *_a: on_redo())
        self.widget.append(self._undo)
        self.widget.append(self._redo)
        self.set_history_state(False, False)
        self.set_tool(ToolType.NONE)

    # -- tool selection -------------------------------------------------
    def _on_tool_toggled(self, button, tool: ToolType) -> None:
        if self._syncing:
            return
        if tool == ToolType.NONE:
            if not button.get_active():
                self._syncing = True
                try:
                    button.set_active(True)
                finally:
                    self._syncing = False
            self.on_tool(ToolType.NONE)
            return
        self.on_tool(tool if button.get_active() else ToolType.NONE)

    def set_tool(self, tool: ToolType) -> None:
        self._syncing = True
        try:
            for t, btn in self._tool_buttons.items():
                btn.set_active(t == tool)
        finally:
            self._syncing = False
        self.set_text_mode(tool == ToolType.TEXT)

    # -- colour ---------------------------------------------------------
    def set_color(self, hex_color: str) -> None:
        self._swatch.set_color(hex_color)

    def _on_preset_clicked(self, _button, hex_color: str) -> None:
        self._color_pop.popdown()
        self.on_color(hex_color)

    def _on_custom_clicked(self, _button) -> None:
        Gtk, Gdk = self._Gtk, self._Gdk
        self._color_pop.popdown()
        dialog = Gtk.ColorDialog()
        parent = self.widget.get_root()

        def done(dlg, result):
            try:
                rgba = dlg.choose_rgba_finish(result)
            except Exception:  # dismissed
                return
            self.on_color("#%02x%02x%02x" % (round(rgba.red * 255), round(rgba.green * 255), round(rgba.blue * 255)))

        dialog.choose_rgba(parent, None, None, done)

    # -- size -----------------------------------------------------------
    def _on_size_adj_changed(self, adj) -> None:
        val = max(1, min(100, int(round(adj.get_value()))))
        self._size_label.set_label(str(val))
        if not self._syncing_entry and self._size_entry.get_text() != str(val):
            self._syncing_entry = True
            try:
                self._size_entry.set_text(str(val))
            finally:
                self._syncing_entry = False
        if self._syncing_size:
            return
        self.on_size(val)

    def _on_size_entry_changed(self, entry) -> None:
        if self._syncing_entry:
            return
        text = entry.get_text().strip()
        if text.isdigit():
            val = max(1, min(100, int(text)))
            self._syncing_entry = True
            try:
                self._size_adj.set_value(val)
            finally:
                self._syncing_entry = False

    def _commit_size_entry(self) -> int:
        text = self._size_entry.get_text().strip()
        if text.isdigit():
            val = max(1, min(100, int(text)))
        else:
            val = max(1, min(100, int(round(self._size_adj.get_value()))))
        self._syncing_entry = True
        try:
            self._size_entry.set_text(str(val))
            self._size_adj.set_value(val)
        finally:
            self._syncing_entry = False
        return val

    def _on_size_entry_activate(self, _entry) -> None:
        self._commit_size_entry()
        self._size_pop.popdown()

    def _on_size_pop_closed(self, _pop) -> None:
        self._commit_size_entry()

    def set_text_mode(self, text_mode: bool) -> None:
        self._text_mode = text_mode

    def set_size(self, value: int) -> None:
        val = max(1, min(100, int(value)))
        self._size_label.set_label(str(val))
        self._syncing_entry = True
        try:
            self._size_entry.set_text(str(val))
        finally:
            self._syncing_entry = False
        self._syncing_size = True
        try:
            self._size_adj.set_value(val)
        finally:
            self._syncing_size = False

    def has_open_popover(self) -> bool:
        return bool(self._color_pop.get_visible() or self._size_pop.get_visible())

    # -- history --------------------------------------------------------
    def set_history_state(self, can_undo: bool, can_redo: bool) -> None:
        self._undo.set_sensitive(can_undo)
        self._redo.set_sensitive(can_redo)


class ActionToolbar:
    """Horizontal toolbar: copy, save, quick save, print, close."""

    def __init__(self, on_action: Callable[[str], None]):
        import gi

        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk

        from .i18n import _

        self.widget = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.widget.add_css_class("snapmark-toolbar")
        items = [
            ("edit-copy-symbolic", _("Copy to clipboard (Ctrl+C)"), "copy"),
            ("document-save-as-symbolic", _("Save as… (Ctrl+S)"), "save"),
            ("document-save-symbolic", _("Quick save (Ctrl+Shift+S)"), "quick_save"),
            ("document-print-symbolic", _("Print… (Ctrl+P)"), "print"),
            ("window-close-symbolic", _("Close (Esc)"), "close"),
        ]
        for icon, tip, action in items:
            btn = Gtk.Button.new_from_icon_name(icon)
            btn.set_tooltip_text(tip)
            btn.connect("clicked", lambda _b, a=action: on_action(a))
            self.widget.append(btn)
