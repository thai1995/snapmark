"""Fullscreen capture overlay: frozen screenshot, region selection and annotation."""

from __future__ import annotations

import math
from typing import Callable, List, Optional, Tuple

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GLib, Graphene, Gsk, Gtk, Pango, PangoCairo

from .config import Config, save_config
from .export import render_selection
from .history import History
from .i18n import _
from .selection import CoordMapper, Handle, Rect, hit_test
from .shapes import (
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
from .toolbars import (
    ActionToolbar,
    AnnotationToolbar,
    ToolType,
    compute_toolbar_positions,
    load_overlay_css,
)

HANDLE_RADIUS = 9.0  # logical pixels
HANDLE_SIZE = 7.0
MIN_SELECTION = 3.0  # image pixels

_CURSORS = {
    Handle.NW: "nw-resize",
    Handle.N: "n-resize",
    Handle.NE: "ne-resize",
    Handle.E: "e-resize",
    Handle.SE: "se-resize",
    Handle.S: "s-resize",
    Handle.SW: "sw-resize",
    Handle.W: "w-resize",
    Handle.MOVE: "move",
}

_IDLE, _SELECTING, _MOVING, _RESIZING, _DRAWING, _TEXT = range(6)


class _CanvasLayout(Gtk.LayoutManager):
    """Places the DrawingArea fullscreen and floating widgets at exact pixel coordinates."""

    def __init__(self, allocate_cb: Callable[[int, int], None]):
        super().__init__()
        self._allocate_cb = allocate_cb

    def do_measure(self, widget, orientation, for_size):
        child = widget.get_first_child()
        if child is not None and child.should_layout():
            return child.measure(orientation, for_size)
        return (0, 0, -1, -1)

    def do_allocate(self, widget, width: int, height: int, baseline: int) -> None:
        self._allocate_cb(width, height)


class _CanvasContainer(Gtk.Widget):
    def __init__(self, allocate_cb: Callable[[int, int], None]):
        super().__init__()
        self.set_layout_manager(_CanvasLayout(allocate_cb))
        self.set_hexpand(True)
        self.set_vexpand(True)

    def add_child(self, child: Gtk.Widget) -> None:
        child.set_parent(self)

    def clear_children(self) -> None:
        child = self.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            child.unparent()
            child = nxt


class CaptureOverlay(Gtk.Window):
    def __init__(
        self,
        app,
        surface: cairo.ImageSurface,
        config: Config,
        on_action: Callable[[str, cairo.ImageSurface], None],
    ):
        super().__init__(application=app)
        load_overlay_css()
        self.surface = surface
        self.config = config
        self.on_action = on_action
        self.iw = surface.get_width()
        self.ih = surface.get_height()

        self.sel: Optional[Rect] = None
        self.tool = ToolType.NONE
        self.color_hex = config.default_color
        self.line_width = config.default_line_width
        self.font_size = config.default_font_size
        self.history = History(on_change=self._on_history_changed)

        self._state = _IDLE
        self._drag_start: Tuple[float, float] = (0.0, 0.0)
        self._drag_orig: Optional[Rect] = None
        self._drag_handle = Handle.NONE
        self._points: List[Tuple[float, float]] = []
        self._preview = None
        self._text_pos: Tuple[float, float] = (0.0, 0.0)
        self._entry_pos: Tuple[float, float] = (0.0, 0.0)
        self._popover: Optional[Gtk.Popover] = None
        self._entry_css = Gtk.CssProvider()
        self._finished = False

        self.set_decorated(False)
        self.set_title("SnapMark")

        # -- widgets ------------------------------------------------------
        self.da = Gtk.DrawingArea()
        self.da.set_hexpand(True)
        self.da.set_vexpand(True)
        self.da.set_focusable(True)
        self.da.set_draw_func(self._draw)
        self.da.set_cursor_from_name("crosshair")

        self.canvas = _CanvasContainer(self._allocate_canvas)
        self.canvas.add_child(self.da)
        self.set_child(self.canvas)

        self.annotation = AnnotationToolbar(
            on_tool=self._on_tool,
            on_color=self._on_color,
            on_size=self._on_size,
            on_undo=self.undo,
            on_redo=self.redo,
            color=self.color_hex,
            size=self.line_width,
        )
        self.actions = ActionToolbar(self._do_action)
        for tb in (self.annotation.widget, self.actions.widget):
            tb.set_visible(False)
            self.canvas.add_child(tb)

        self.entry = Gtk.Entry()
        self.entry.add_css_class("snapmark-entry")
        self.entry.set_width_chars(10)
        self.entry.set_visible(False)
        self.entry.connect("activate", lambda *_a: self._commit_text())
        entry_keys = Gtk.EventControllerKey()
        entry_keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        entry_keys.connect("key-pressed", self._on_entry_key)
        self.entry.add_controller(entry_keys)
        self.canvas.add_child(self.entry)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), self._entry_css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1
        )

        # -- input controllers -------------------------------------------
        drag = Gtk.GestureDrag()
        drag.set_button(1)
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        self.da.add_controller(drag)

        right = Gtk.GestureClick()
        right.set_button(3)
        right.connect("pressed", self._on_right_click)
        self.da.add_controller(right)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        self.da.add_controller(motion)

        scroll = Gtk.EventControllerScroll()
        scroll.set_flags(Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.connect("scroll", self._on_scroll)
        self.da.add_controller(scroll)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)

        self.connect("close-request", self._on_close_request)
        self.connect("destroy", lambda *_a: self.canvas.clear_children())
        self.da.connect("resize", lambda *_a: self._update_layout())

        # "Keep selected area position".
        if config.keep_selection and config.last_selection:
            x, y, w, h = config.last_selection
            restored = Rect(x, y, w, h).clamped(self.iw, self.ih)
            if restored.w >= MIN_SELECTION and restored.h >= MIN_SELECTION:
                self.sel = restored

        self.fullscreen()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def present_overlay(self) -> None:
        self.present()
        self.da.grab_focus()
        GLib.idle_add(self._update_layout)

    def _mapper(self) -> CoordMapper:
        return CoordMapper(self.iw, self.ih, max(1, self.da.get_width()), max(1, self.da.get_height()))

    def _to_image(self, x: float, y: float) -> Tuple[float, float]:
        ix, iy = self._mapper().to_image(x, y)
        return max(0.0, min(ix, self.iw)), max(0.0, min(iy, self.ih))

    def _shift_pressed(self, gesture=None) -> bool:
        if gesture is not None:
            return bool(gesture.get_current_event_state() & Gdk.ModifierType.SHIFT_MASK)
        return False

    def _current_size(self) -> int:
        return self.font_size if self.tool == ToolType.TEXT else self.line_width

    def _on_history_changed(self) -> None:
        if hasattr(self, "annotation"):
            self.annotation.set_history_state(self.history.can_undo, self.history.can_redo)
        self.da.queue_draw()

    def undo(self) -> None:
        self._commit_text()
        self.history.undo()

    def redo(self) -> None:
        self.history.redo()

    # ------------------------------------------------------------------
    # Toolbars
    # ------------------------------------------------------------------
    @staticmethod
    def _toolbar_size(tb: Gtk.Widget) -> Tuple[int, int]:
        _, w, _, _ = tb.measure(Gtk.Orientation.HORIZONTAL, -1)
        _, h, _, _ = tb.measure(Gtk.Orientation.VERTICAL, -1)
        return max(1, w), max(1, h)

    @staticmethod
    def _place_widget(child: Gtk.Widget, x: float, y: float, max_w: int = 0, max_h: int = 0) -> None:
        _, w, _, _ = child.measure(Gtk.Orientation.HORIZONTAL, -1)
        _, h, _, _ = child.measure(Gtk.Orientation.VERTICAL, -1)
        w, h = max(1, w), max(1, h)
        px = float(int(round(x)))
        py = float(int(round(y)))
        if max_w > 0:
            px = max(0.0, min(px, float(max(0, max_w - w))))
        if max_h > 0:
            py = max(0.0, min(py, float(max(0, max_h - h))))
        pt = Graphene.Point()
        pt.init(px, py)
        child.allocate(w, h, -1, Gsk.Transform().translate(pt))

    def _allocate_canvas(self, width: int, height: int) -> None:
        self.da.allocate(width, height, -1, None)
        if width <= 0 or height <= 0:
            return
        if (
            self.sel is not None
            and self._state != _SELECTING
            and self.annotation.widget.get_visible()
            and self.actions.widget.get_visible()
        ):
            a_w, a_h = self._toolbar_size(self.annotation.widget)
            h_w, h_h = self._toolbar_size(self.actions.widget)
            logical = CoordMapper(self.iw, self.ih, width, height).rect_to_logical(self.sel)
            (hx, hy), (vx, vy) = compute_toolbar_positions(logical, width, height, (h_w, h_h), (a_w, a_h))
            self._place_widget(self.actions.widget, hx, hy)
            self._place_widget(self.annotation.widget, vx, vy)
        if self.entry.get_visible():
            self._place_widget(self.entry, self._entry_pos[0], self._entry_pos[1], width, height)

    def _update_layout(self, *_args) -> bool:
        visible = self.sel is not None and self._state != _SELECTING
        self.annotation.widget.set_visible(visible)
        self.actions.widget.set_visible(visible)
        self.canvas.queue_allocate()
        return False

    def _on_tool(self, tool: ToolType) -> None:
        self._commit_text()
        self.tool = tool
        self.annotation.set_tool(tool)
        self.annotation.set_size(self._current_size())
        self.da.grab_focus()

    def _on_color(self, hex_color: str) -> None:
        self.color_hex = hex_color
        self.annotation.set_color(hex_color)
        self._restyle_entry()

    def _on_size(self, value: int) -> None:
        self._set_size(value)

    def _set_size(self, value: int) -> None:
        clamped = max(1, min(100, int(value)))
        if self.tool == ToolType.TEXT:
            self.font_size = clamped
        else:
            self.line_width = clamped
        self.annotation.set_size(self._current_size())
        self._restyle_entry()

    # ------------------------------------------------------------------
    # Drawing
    # ------------------------------------------------------------------
    def _draw(self, _area, cr, w: int, h: int) -> None:
        m = CoordMapper(self.iw, self.ih, max(1, w), max(1, h))
        cr.save()
        cr.scale(w / self.iw, h / self.ih)
        cr.set_source_surface(self.surface, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_BEST)
        cr.paint()
        cr.restore()

        # Dim everything outside the selection.
        cr.save()
        cr.set_source_rgba(0, 0, 0, 0.48)
        cr.rectangle(0, 0, w, h)
        ls = m.rect_to_logical(self.sel) if self.sel else None
        if ls is not None:
            cr.rectangle(ls.x, ls.y, ls.w, ls.h)
            cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        cr.fill()
        cr.restore()

        if ls is None:
            if self._state != _SELECTING:
                self._draw_hint(cr, w, h)
            return

        # Annotations, clipped to the selection.
        cr.save()
        cr.rectangle(ls.x, ls.y, ls.w, ls.h)
        cr.clip()
        cr.scale(w / self.iw, h / self.ih)
        for shape in self.history.items:
            shape.draw(cr)
        if self._preview is not None:
            self._preview.draw(cr)
        cr.restore()

        # Outline: white line with a dark dashed line on top.
        cr.save()
        cr.set_line_width(1)
        cr.rectangle(ls.x + 0.5, ls.y + 0.5, max(0, ls.w - 1), max(0, ls.h - 1))
        cr.set_source_rgba(1, 1, 1, 0.95)
        cr.stroke_preserve()
        cr.set_source_rgba(0.1, 0.1, 0.1, 0.9)
        cr.set_dash([4, 4])
        cr.stroke()
        cr.restore()

        # Resize handles.
        if self._state != _DRAWING:
            for hx, hy in ls_handles(ls):
                cr.rectangle(hx - HANDLE_SIZE / 2, hy - HANDLE_SIZE / 2, HANDLE_SIZE, HANDLE_SIZE)
                cr.set_source_rgb(1, 1, 1)
                cr.fill_preserve()
                cr.set_source_rgba(0.1, 0.1, 0.1, 0.9)
                cr.set_line_width(1)
                cr.stroke()

        # Size badge.
        _x, _y, rw, rh = self.sel.as_int_tuple()
        label = f"{rw} × {rh}"
        by = ls.y - 26 if ls.y >= 30 else ls.y + 6
        bx = ls.x if ls.y >= 30 else ls.x + 6
        self._draw_label(cr, label, bx, by)

    def _text_layout(self, cr, text: str, size_pt: int = 10):
        layout = PangoCairo.create_layout(cr)
        layout.set_font_description(Pango.FontDescription.from_string(f"Sans {size_pt}"))
        layout.set_text(text, -1)
        return layout

    def _draw_label(self, cr, text: str, x: float, y: float) -> None:
        layout = self._text_layout(cr, text)
        tw, th = layout.get_pixel_size()
        pad_x, pad_y = 7, 3
        self._round_rect(cr, x, y, tw + 2 * pad_x, th + 2 * pad_y, 5)
        cr.set_source_rgba(0.1, 0.1, 0.12, 0.85)
        cr.fill()
        cr.set_source_rgb(1, 1, 1)
        cr.move_to(x + pad_x, y + pad_y)
        PangoCairo.show_layout(cr, layout)

    def _draw_hint(self, cr, w: int, h: int) -> None:
        text = _("Drag to select an area  •  Right-click for menu  •  Esc to cancel")
        layout = self._text_layout(cr, text, 12)
        tw, th = layout.get_pixel_size()
        pad_x, pad_y = 18, 9
        x = (w - tw) / 2 - pad_x
        y = (h - th) / 2 - pad_y
        self._round_rect(cr, x, y, tw + 2 * pad_x, th + 2 * pad_y, (th + 2 * pad_y) / 2)
        cr.set_source_rgba(0.1, 0.1, 0.12, 0.85)
        cr.fill()
        cr.set_source_rgb(1, 1, 1)
        cr.move_to(x + pad_x, y + pad_y)
        PangoCairo.show_layout(cr, layout)

    @staticmethod
    def _round_rect(cr, x: float, y: float, w: float, h: float, r: float) -> None:
        r = min(r, w / 2, h / 2)
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()

    # ------------------------------------------------------------------
    # Pointer handling
    # ------------------------------------------------------------------
    def _hit(self, x: float, y: float) -> Handle:
        m = self._mapper()
        if self.sel is None:
            return Handle.NONE
        ls = m.rect_to_logical(self.sel)
        return hit_test(ls, x, y, HANDLE_RADIUS)

    def _on_motion(self, _ctrl, x: float, y: float) -> None:
        if self._state != _IDLE:
            return
        handle = self._hit(x, y)
        if self.tool != ToolType.NONE and handle in (Handle.MOVE,):
            name = "text" if self.tool == ToolType.TEXT else "crosshair"
        else:
            name = _CURSORS.get(handle, "crosshair")
        self.da.set_cursor_from_name(name)

    def _on_drag_begin(self, gesture, x: float, y: float) -> None:
        self._close_popover()
        self._commit_text()
        self.da.grab_focus()
        handle = self._hit(x, y)
        self._drag_start = self._to_image(x, y)
        self._drag_orig = self.sel
        self._points = []
        self._preview = None

        if self.sel is not None and self.tool != ToolType.NONE and handle == Handle.MOVE:
            ix, iy = self._drag_start
            if self.tool == ToolType.TEXT:
                self._begin_text(ix, iy, x, y)
                return
            self._state = _DRAWING
            self._points = [(ix, iy)]
            self._preview = self._make_shape(self._drag_start, self._drag_start, False)
            self.da.queue_draw()
            return

        if self.sel is not None and handle != Handle.NONE:
            self._drag_handle = handle
            self._state = _MOVING if handle == Handle.MOVE else _RESIZING
        else:
            self._state = _SELECTING
            self.sel = None
            self.history.clear()
            self._preview = None
            self._update_layout()
        self.da.queue_draw()

    def _on_drag_update(self, gesture, ox: float, oy: float) -> None:
        if self._state == _IDLE or self._state == _TEXT:
            return
        sx, sy = self._drag_start
        scale_x, scale_y = self._mapper().scale_x, self._mapper().scale_y
        dx, dy = ox * scale_x, oy * scale_y
        cx, cy = sx + dx, sy + dy
        if self._state == _SELECTING:
            self.sel = Rect.from_points(sx, sy, cx, cy).clamped(self.iw, self.ih)
        elif self._state == _MOVING and self._drag_orig is not None and self.sel is not None:
            old_sel = self.sel
            new_sel = self._drag_orig.translated(dx, dy, self.iw, self.ih)
            self.sel = new_sel
            step_dx = new_sel.x - old_sel.x
            step_dy = new_sel.y - old_sel.y
            if step_dx or step_dy:
                self.history.translate_all(step_dx, step_dy)
            self._update_layout()
        elif self._state == _RESIZING and self._drag_orig is not None:
            self.sel = self._drag_orig.resized(self._drag_handle, dx, dy, self.iw, self.ih, MIN_SELECTION)
            self._update_layout()
        elif self._state == _DRAWING and self.sel is not None:
            point = self._clamp_to_selection((cx, cy))
            if self.tool in (ToolType.PEN, ToolType.MARKER):
                self._points.append(point)
            self._preview = self._make_shape((sx, sy), point, self._shift_pressed(gesture))
        self.da.queue_draw()

    def _on_drag_end(self, gesture, ox: float, oy: float) -> None:
        state = self._state
        if state == _SELECTING:
            if self.sel is not None and (self.sel.w < MIN_SELECTION or self.sel.h < MIN_SELECTION):
                self.sel = None
        elif state == _DRAWING and self._preview is not None:
            self._on_drag_update(gesture, ox, oy)
            if self._preview is not None:
                self.history.push(self._preview)
            self._preview = None
        if state != _TEXT:
            self._state = _IDLE
        self._drag_handle = Handle.NONE
        if state in (_SELECTING, _MOVING, _RESIZING):
            self._update_layout()
        self.da.queue_draw()

    def _clamp_to_selection(self, p: Tuple[float, float]) -> Tuple[float, float]:
        if self.sel is None:
            return p
        return (
            max(self.sel.left, min(p[0], self.sel.right)),
            max(self.sel.top, min(p[1], self.sel.bottom)),
        )

    def _make_shape(self, start, cur, shift: bool):
        scale = self._mapper().scale_x
        color = Color.from_hex(self.color_hex)
        width = self.line_width * scale
        tool = self.tool
        if tool == ToolType.PEN:
            return PenShape(list(self._points) or [start], color, width)
        if tool == ToolType.MARKER:
            return MarkerShape(list(self._points) or [start], color, width)
        if tool == ToolType.LINE:
            return LineShape(start, snap_45(start, cur) if shift else cur, color, width)
        if tool == ToolType.ARROW:
            return ArrowShape(start, snap_45(start, cur) if shift else cur, color, width)
        if tool == ToolType.RECT:
            return RectShape.from_points(start, snap_square(start, cur) if shift else cur, color, width)
        return None

    def _on_scroll(self, _ctrl, _dx: float, dy: float) -> bool:
        if self.tool == ToolType.NONE:
            return False
        step = 2 if self.tool == ToolType.TEXT else 1
        self._set_size(self._current_size() + (-step if dy > 0 else step))
        return True

    # ------------------------------------------------------------------
    # Text tool
    # ------------------------------------------------------------------
    def _begin_text(self, ix: float, iy: float, lx: float, ly: float) -> None:
        self._state = _TEXT
        self._text_pos = (ix, iy)
        self._entry_pos = (max(0.0, lx - 3.0), max(0.0, ly - 3.0))
        self._restyle_entry()
        self.entry.set_text("")
        self.entry.set_visible(True)
        self.canvas.queue_allocate()
        GLib.idle_add(self._focus_entry)

    def _focus_entry(self) -> bool:
        self.entry.grab_focus()
        return False

    def _restyle_entry(self) -> None:
        scale = self._mapper().scale_x
        px = max(8.0, self.font_size / scale)
        color = Color.from_hex(self.color_hex)
        luminance = 0.299 * color.r + 0.587 * color.g + 0.114 * color.b
        bg = "rgba(0,0,0,0.45)" if luminance > 0.6 else "rgba(255,255,255,0.8)"
        css = (
            f".snapmark-entry {{ font-size: {px:.1f}px; font-weight: bold; "
            f"color: {self.color_hex}; background: {bg}; }}"
        )
        self._entry_css.load_from_string(css)

    def _commit_text(self) -> None:
        if not self.entry.get_visible():
            return
        text = self.entry.get_text()
        self.entry.set_visible(False)
        if self._state == _TEXT:
            self._state = _IDLE
        if text.strip():
            scale = self._mapper().scale_x
            self.history.push(
                TextShape(
                    self._text_pos[0],
                    self._text_pos[1],
                    text,
                    Color.from_hex(self.color_hex),
                    self.font_size * scale,
                )
            )
        self.da.grab_focus()

    def _cancel_text(self) -> None:
        self.entry.set_visible(False)
        if self._state == _TEXT:
            self._state = _IDLE
        self.da.grab_focus()

    def _on_entry_key(self, _ctrl, keyval, _keycode, _state) -> bool:
        if keyval == Gdk.KEY_Escape:
            self._cancel_text()
            return True
        return False

    # ------------------------------------------------------------------
    # Keyboard
    # ------------------------------------------------------------------
    def _on_key(self, _ctrl, keyval, _keycode, state) -> bool:
        if self.entry.get_visible() or self.annotation.has_open_popover():
            return False
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        key = Gdk.keyval_to_lower(keyval)

        if keyval == Gdk.KEY_Escape:
            self.close()
            return True
        if ctrl:
            if key == Gdk.KEY_a:
                self._select_all()
            elif key == Gdk.KEY_c:
                self._do_action("copy")
            elif key == Gdk.KEY_s:
                self._do_action("quick_save" if shift else "save")
            elif key == Gdk.KEY_p:
                self._do_action("print")
            elif key == Gdk.KEY_z:
                self.redo() if shift else self.undo()
            elif key == Gdk.KEY_y:
                self.redo()
            else:
                return False
            return True
        arrows = {
            Gdk.KEY_Left: (-1, 0),
            Gdk.KEY_Right: (1, 0),
            Gdk.KEY_Up: (0, -1),
            Gdk.KEY_Down: (0, 1),
        }
        if keyval in arrows and self.sel is not None:
            dx, dy = arrows[keyval]
            if shift:
                handle = Handle.SE
                self.sel = self.sel.resized(handle, dx, dy, self.iw, self.ih, MIN_SELECTION)
            else:
                old_sel = self.sel
                self.sel = self.sel.translated(dx, dy, self.iw, self.ih)
                step_dx = self.sel.x - old_sel.x
                step_dy = self.sel.y - old_sel.y
                if step_dx or step_dy:
                    self.history.translate_all(step_dx, step_dy)
            self._update_layout()
            self.da.queue_draw()
            return True
        return False

    def _select_all(self) -> None:
        self.sel = Rect(0, 0, self.iw, self.ih)
        self._update_layout()
        self.da.queue_draw()

    # ------------------------------------------------------------------
    # Context menu
    # ------------------------------------------------------------------
    def _on_right_click(self, _gesture, _n_press, x: float, y: float) -> None:
        if self._state != _IDLE:
            return
        self._commit_text()
        self._close_popover()
        entries: List[Optional[Tuple[str, str, str]]] = []
        if self.sel is not None:
            entries += [
                (_("Copy"), "Ctrl+C", "copy"),
                (_("Save as…"), "Ctrl+S", "save"),
                (_("Quick save"), "Ctrl+Shift+S", "quick_save"),
                (_("Print…"), "Ctrl+P", "print"),
                None,
            ]
        entries += [
            (_("Select all"), "Ctrl+A", "select_all"),
            (_("Close"), "Esc", "close"),
        ]

        pop = Gtk.Popover()
        pop.set_has_arrow(False)
        pop.set_parent(self.da)
        pop.set_position(Gtk.PositionType.BOTTOM)
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        pop.set_pointing_to(rect)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        for entry in entries:
            if entry is None:
                box.append(Gtk.Separator(margin_top=3, margin_bottom=3))
                continue
            label, accel, action = entry
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=24)
            name = Gtk.Label(label=label, xalign=0, hexpand=True)
            hint = Gtk.Label(label=accel, xalign=1)
            hint.add_css_class("dim-label")
            row.append(name)
            row.append(hint)
            btn = Gtk.Button()
            btn.add_css_class("flat")
            btn.set_child(row)
            btn.connect("clicked", self._on_menu_action, action)
            box.append(btn)
        pop.set_child(box)
        pop.connect("closed", self._on_popover_closed)
        self._popover = pop
        pop.popup()

    def _on_menu_action(self, _button, action: str) -> None:
        self._close_popover()
        if action == "select_all":
            self._select_all()
        else:
            self._do_action(action)

    def _on_popover_closed(self, pop) -> None:
        GLib.idle_add(self._unparent_popover, pop)

    def _unparent_popover(self, pop) -> bool:
        if pop.get_parent() is not None:
            pop.unparent()
        if self._popover is pop:
            self._popover = None
        return False

    def _close_popover(self) -> None:
        pop = self._popover
        if pop is not None:
            self._popover = None
            if pop.get_parent() is not None:
                pop.popdown()
                pop.unparent()

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _do_action(self, action: str) -> None:
        if action == "close":
            self.close()
            return
        self._commit_text()
        if self.sel is None or self._finished:
            return
        self._finished = True
        rendered = render_selection(self.surface, self.sel, self.history.items)
        try:
            self.on_action(action, rendered)
        finally:
            self.close()

    def _on_close_request(self, *_args) -> bool:
        self._close_popover()
        if self.config.keep_selection and self.sel is not None:
            x, y, w, h = self.sel.as_int_tuple()
            self.config.last_selection = [x, y, w, h]
            try:
                save_config(self.config)
            except OSError:
                pass
        return False


def ls_handles(ls: Rect):
    return list(ls.handle_positions().values())
