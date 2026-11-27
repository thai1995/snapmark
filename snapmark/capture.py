"""Screen capture through the xdg-desktop-portal Screenshot interface (Wayland-safe)."""

from __future__ import annotations

import os
import uuid
from typing import Callable, Optional

import cairo
import gi

gi.require_version("Gio", "2.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gio, GLib

PORTAL_BUS = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
SCREENSHOT_IFACE = "org.freedesktop.portal.Screenshot"
REQUEST_IFACE = "org.freedesktop.portal.Request"


def load_image_surface(path: str) -> cairo.ImageSurface:
    """Load an image file into an ARGB32 cairo surface."""
    try:
        loaded = cairo.ImageSurface.create_from_png(path)
        if loaded.get_format() == cairo.FORMAT_ARGB32:
            return loaded
        out = cairo.ImageSurface(cairo.FORMAT_ARGB32, loaded.get_width(), loaded.get_height())
        cr = cairo.Context(out)
        cr.set_source_surface(loaded, 0, 0)
        cr.paint()
        return out
    except Exception:
        from gi.repository import GdkPixbuf

        pixbuf = GdkPixbuf.Pixbuf.new_from_file(path)
        out = cairo.ImageSurface(cairo.FORMAT_ARGB32, pixbuf.get_width(), pixbuf.get_height())
        data = out.get_data()
        stride = out.get_stride()
        n_channels = pixbuf.get_n_channels()
        src = pixbuf.get_pixels()
        src_stride = pixbuf.get_rowstride()
        has_alpha = pixbuf.get_has_alpha()
        for y in range(pixbuf.get_height()):
            for x in range(pixbuf.get_width()):
                s = y * src_stride + x * n_channels
                d = y * stride + x * 4
                r, g, b = src[s], src[s + 1], src[s + 2]
                a = src[s + 3] if has_alpha else 255
                data[d : d + 4] = bytes((b * a // 255, g * a // 255, r * a // 255, a))
        out.mark_dirty()
        return out


def _remove_portal_file(path: Optional[str]) -> None:
    """Delete the intermediate image file created by the non-interactive screenshot portal.

    ``xdg-desktop-portal-gnome`` delegates non-interactive screenshots to
    ``org.gnome.Shell.Screenshot`` with a relative filename (``"Screenshot"``),
    which writes ``Screenshot.png`` (or ``Screenshot-N.png``) directly into
    ``$XDG_PICTURES_DIR`` (or ``$HOME``) rather than ``/tmp``.  Remove this
    intermediate file once loaded (or if loading fails) so nothing is left
    behind in Pictures.
    """
    if not path or os.path.islink(path) or not os.path.isfile(path):
        return
    try:
        os.unlink(path)
    except OSError:
        pass


def export_window_handle(window, callback: Callable[[str, Callable[[], None]], None]) -> None:
    """Export an XDG-portal parent_window handle (e.g. ``wayland:<id>``) for ``window``."""
    surface = window.get_surface()
    try:
        gi.require_version("GdkWayland", "4.0")
        from gi.repository import GdkWayland
    except (ValueError, ImportError):
        callback("", lambda: None)
        return

    if surface is None or not isinstance(surface, GdkWayland.WaylandToplevel):
        callback("", lambda: None)
        return

    state = {"unexported": False}

    def unexport() -> None:
        if not state["unexported"]:
            state["unexported"] = True
            try:
                GdkWayland.WaylandToplevel.unexport_handle(surface)
            except Exception:
                pass

    def on_exported(_toplevel, handle: str, *_extra) -> None:
        callback(f"wayland:{handle}" if handle else "", unexport)

    try:
        ok = GdkWayland.WaylandToplevel.export_handle(surface, on_exported)
    except Exception:
        ok = False
    if not ok:
        callback("", lambda: None)


def capture_screen(
    connection: Optional[Gio.DBusConnection],
    on_success: Callable[[cairo.ImageSurface], None],
    on_cancel: Callable[[], None],
    on_error: Callable[[str], None],
    *,
    parent_window: str = "",
    on_permission_denied: Optional[Callable[[], None]] = None,
) -> None:
    """Ask the portal for a non-interactive screenshot of the whole screen."""
    try:
        conn = connection or Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except GLib.Error as exc:
        on_error(str(exc.message))
        return

    token = f"snapmark_{os.getpid()}_{uuid.uuid4().hex[:8]}"
    sender = conn.get_unique_name().lstrip(":").replace(".", "_")
    state = {"sub": None, "done": False}

    def unsubscribe() -> None:
        if state["sub"] is not None:
            conn.signal_unsubscribe(state["sub"])
            state["sub"] = None

    def subscribe(request_path: str) -> None:
        unsubscribe()
        state["sub"] = conn.signal_subscribe(
            PORTAL_BUS, REQUEST_IFACE, "Response", request_path, None, Gio.DBusSignalFlags.NONE, on_response
        )

    def on_response(_conn, _sender, _path, _iface, _signal, params) -> None:
        if state["done"]:
            return
        state["done"] = True
        unsubscribe()
        code, results = params.unpack()
        if code == 1:
            on_cancel()
            return
        if code == 2 and on_permission_denied is not None:
            on_permission_denied()
            return
        if code != 0:
            on_error(f"Screenshot portal returned error code {code}")
            return
        uri = results.get("uri")
        if not uri:
            on_error("Screenshot portal returned no image")
            return
        path = Gio.File.new_for_uri(uri).get_path()
        if not path:
            on_error("Screenshot portal returned non-local image")
            return
        try:
            surface = load_image_surface(path)
        except Exception as exc:  # noqa: BLE001
            on_error(f"Could not load screenshot: {exc}")
            return
        finally:
            _remove_portal_file(path)
        on_success(surface)

    subscribe(f"/org/freedesktop/portal/desktop/request/{sender}/{token}")

    def on_call_done(source, result) -> None:
        try:
            reply = source.call_finish(result)
        except GLib.Error as exc:
            state["done"] = True
            unsubscribe()
            on_error(str(exc.message))
            return
        handle = reply.unpack()[0]
        expected = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"
        if handle != expected and not state["done"]:
            subscribe(handle)

    options = {
        "handle_token": GLib.Variant("s", token),
        "interactive": GLib.Variant("b", False),
    }
    conn.call(
        PORTAL_BUS,
        PORTAL_PATH,
        SCREENSHOT_IFACE,
        "Screenshot",
        GLib.Variant("(sa{sv})", (parent_window, options)),
        GLib.VariantType.new("(o)"),
        Gio.DBusCallFlags.NONE,
        -1,
        None,
        on_call_done,
    )
