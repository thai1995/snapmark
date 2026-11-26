"""Rendering the selection and exporting it (clipboard, files, printing)."""

from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path
from typing import Optional, Sequence, Union

import cairo

from .selection import Rect

_open_print_operations: set = set()


def render_selection(source: cairo.ImageSurface, rect: Rect, shapes: Sequence) -> cairo.ImageSurface:
    """Crop ``rect`` out of ``source`` at 1:1 physical pixels and draw ``shapes`` on it."""
    rx, ry, rw, rh = rect.as_int_tuple()
    rx = max(0, min(rx, source.get_width() - 1))
    ry = max(0, min(ry, source.get_height() - 1))
    rw = max(1, min(rw, source.get_width() - rx))
    rh = max(1, min(rh, source.get_height() - ry))
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, rw, rh)
    cr = cairo.Context(out)
    cr.set_source_surface(source, -rx, -ry)
    cr.paint()
    cr.translate(-rx, -ry)
    for shape in shapes:
        shape.draw(cr)
    out.flush()
    return out


def surface_to_png_bytes(surface: cairo.ImageSurface) -> bytes:
    buf = io.BytesIO()
    surface.write_to_png(buf)
    return buf.getvalue()


def surface_to_texture(surface: cairo.ImageSurface):
    import gi

    gi.require_version("Gdk", "4.0")
    from gi.repository import Gdk, GLib

    surface.flush()
    data = bytes(surface.get_data())
    return Gdk.MemoryTexture.new(
        surface.get_width(),
        surface.get_height(),
        Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED,
        GLib.Bytes.new(data),
        surface.get_stride(),
    )


def copy_surface_to_clipboard(display, surface: cairo.ImageSurface) -> None:
    """Put the image on the clipboard as both ``image/png`` and a texture."""
    import gi

    gi.require_version("Gdk", "4.0")
    from gi.repository import Gdk, GLib

    png = GLib.Bytes.new(surface_to_png_bytes(surface))
    texture = surface_to_texture(surface)
    provider = Gdk.ContentProvider.new_union(
        [
            Gdk.ContentProvider.new_for_bytes("image/png", png),
            Gdk.ContentProvider.new_for_value(texture),
        ]
    )
    display.get_clipboard().set_content(provider)


def normalize_format(image_format: str) -> str:
    return "jpg" if image_format.lower() in ("jpg", "jpeg") else "png"


def save_surface(
    surface: cairo.ImageSurface,
    path: Union[str, Path],
    image_format: str = "png",
    jpeg_quality: int = 92,
) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if normalize_format(image_format) == "png":
        surface.write_to_png(str(path))
        return path

    import gi

    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf

    flat = cairo.ImageSurface(cairo.FORMAT_RGB24, surface.get_width(), surface.get_height())
    cr = cairo.Context(flat)
    cr.set_source_rgb(1, 1, 1)
    cr.paint()
    cr.set_source_surface(surface, 0, 0)
    cr.paint()
    flat.flush()
    buf = io.BytesIO()
    flat.write_to_png(buf)
    loader = GdkPixbuf.PixbufLoader.new_with_type("png")
    loader.write(buf.getvalue())
    loader.close()
    pixbuf = loader.get_pixbuf()
    quality = max(10, min(100, int(jpeg_quality)))
    pixbuf.savev(str(path), "jpeg", ["quality"], [str(quality)])
    return path


def generate_unique_path(
    save_dir: Union[str, Path],
    pattern: str,
    image_format: str,
    now: Optional[datetime] = None,
) -> Path:
    now = now or datetime.now()
    ext = normalize_format(image_format)
    try:
        stem = now.strftime(pattern)
    except ValueError:
        stem = now.strftime("Screenshot_%Y-%m-%d_%H-%M-%S")
    stem = stem.replace("/", "_").strip() or "Screenshot"
    directory = Path(save_dir)
    candidate = directory / f"{stem}.{ext}"
    counter = 1
    while candidate.exists():
        candidate = directory / f"{stem}_{counter}.{ext}"
        counter += 1
    return candidate


def print_surface(parent, surface: cairo.ImageSurface) -> None:
    """Print the image on a single page, scaled to fit and centred."""
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk

    op = Gtk.PrintOperation()
    op.set_n_pages(1)
    op.set_unit(Gtk.Unit.POINTS)
    _open_print_operations.add(op)

    def draw_page(_op, context, _page):
        cr = context.get_cairo_context()
        pw, ph = context.get_width(), context.get_height()
        iw, ih = surface.get_width(), surface.get_height()
        scale = min(pw / iw, ph / ih)
        cr.translate((pw - iw * scale) / 2, (ph - ih * scale) / 2)
        cr.scale(scale, scale)
        cr.set_source_surface(surface, 0, 0)
        cr.paint()

    def done(_op, _result):
        _open_print_operations.discard(op)

    op.connect("draw-page", draw_page)
    op.connect("done", done)
    try:
        op.run(Gtk.PrintOperationAction.PRINT_DIALOG, parent)
    except Exception:
        _open_print_operations.discard(op)
        raise
