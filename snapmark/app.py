"""Application object: lifecycle, actions, notifications and export handling."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

try:
    gi.require_version("GdkWayland", "4.0")
    from gi.repository import GdkWayland  # noqa: F401
except (ValueError, ImportError):
    pass

from . import APP_ID, APP_NAME, __version__
from . import autostart, hotkey
from .capture import capture_screen, export_window_handle
from .config import Config, load_config, save_config
from .export import (
    copy_surface_to_clipboard,
    generate_unique_path,
    normalize_format,
    print_surface,
    save_surface,
    surface_to_png_bytes,
)
from .i18n import _, setup_i18n
from .overlay import CaptureOverlay
from .preferences import PreferencesWindow, accelerator_label
from .tray import TrayIcon

CAPTURE_DELAY_MS = 150  # lets menus / tooltips disappear before the screenshot


class _TokenLaunchContext(Gio.AppLaunchContext):
    """Forwards an existing Wayland activation token to the launched viewer/file manager."""

    def __init__(self, token: Optional[str]) -> None:
        super().__init__()
        self._token = token
        if token:
            self.setenv("XDG_ACTIVATION_TOKEN", token)
            self.setenv("DESKTOP_STARTUP_ID", token)

    def do_get_startup_notify_id(self, _info, _files):
        return self._token


class SnapMarkApp(Adw.Application):
    def __init__(self) -> None:
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        GLib.set_application_name(APP_NAME)
        GLib.set_prgname(APP_ID)
        self.config: Config = load_config()
        setup_i18n(self.config.language)
        self._busy = False
        self._tray: Optional[TrayIcon] = None
        self._prefs: Optional[PreferencesWindow] = None
        self._first_run_shown = False
        self._activation_token: Optional[str] = None

        flag = GLib.OptionFlags.NONE
        none = GLib.OptionArg.NONE
        self.add_main_option("capture", 0, flag, none, "Capture a region of the screen", None)
        self.add_main_option("fullscreen-to-clipboard", 0, flag, none, "Copy the whole screen to the clipboard", None)
        self.add_main_option("fullscreen-save", 0, flag, none, "Save the whole screen to the default folder", None)
        self.add_main_option("preferences", 0, flag, none, "Open the preferences", None)
        self.add_main_option("background", 0, flag, none, "Start in the background (tray icon only)", None)
        self.add_main_option("version", 0, flag, none, "Print the version and exit", None)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def do_before_emit(self, platform_data: GLib.Variant) -> None:
        if platform_data is not None:
            try:
                data = platform_data.unpack()
                if isinstance(data, dict):
                    token = data.get("activation-token") or data.get("desktop-startup-id")
                    if isinstance(token, str) and token:
                        self._activation_token = token
            except Exception:
                pass
        Adw.Application.do_before_emit(self, platform_data)

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        self.hold()  # stay resident: clipboard ownership and the tray icon
        self._add_actions()
        self._tray = TrayIcon(self)
        self._tray.start()
        if self.config.first_run_done:
            hotkey.sync_hotkeys(self.config)
        if self.config.autostart != autostart.is_autostart_enabled():
            try:
                autostart.set_autostart(self.config.autostart)
            except OSError:
                pass

    def do_shutdown(self) -> None:
        if self._tray is not None:
            self._tray.stop()
        Adw.Application.do_shutdown(self)

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        options = command_line.get_options_dict().end().unpack()
        if options.get("version"):
            command_line.print_literal(f"{APP_NAME} {__version__}\n")
            return 0
        handled = False
        for name in ("capture", "fullscreen-to-clipboard", "fullscreen-save", "preferences"):
            if options.get(name):
                handled = True
                self.activate_action(name, None)
        if not handled:
            if not self.config.first_run_done:
                self._show_first_run()
            elif not options.get("background"):
                self.activate_action("capture", None)
        return 0

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _add_actions(self) -> None:
        def add(name, callback, param=None):
            action = Gio.SimpleAction.new(name, GLib.VariantType.new(param) if param else None)
            action.connect("activate", callback)
            self.add_action(action)

        add("capture", lambda *_a: self.capture())
        add("fullscreen-to-clipboard", lambda *_a: self.capture_fullscreen("copy"))
        add("fullscreen-save", lambda *_a: self.capture_fullscreen("quick_save"))
        add("preferences", lambda *_a: self.show_preferences())
        add("open-folder", lambda _a, param: self.open_folder(param.get_string()), "s")
        add("open-file", lambda _a, param: self.open_file(param.get_string()), "s")
        add("open-screenshots-folder", lambda *_a: self.open_folder(self.config.save_dir))
        add("noop", lambda *_a: self._finish_startup_notification())
        add("quit", lambda *_a: self.quit())

    def _finish_startup_notification(self) -> None:
        self._activation_token = None
        display = Gdk.Display.get_default()
        if display is None:
            return
        startup_id = display.get_startup_notification_id()
        if startup_id:
            display.notify_startup_complete(startup_id)

    def _launch_path(self, path: str) -> None:
        token = self._activation_token
        self._activation_token = None
        if not token:
            display = Gdk.Display.get_default()
            if display is not None:
                token = display.get_startup_notification_id()
        ctx = _TokenLaunchContext(token)
        uri = Gio.File.new_for_path(path).get_uri()

        def done(_src, res) -> None:
            try:
                Gio.AppInfo.launch_default_for_uri_finish(res)
            except GLib.Error:
                pass

        Gio.AppInfo.launch_default_for_uri_async(uri, ctx, None, done)

    def open_folder(self, path: str) -> None:
        try:
            os.makedirs(path, exist_ok=True)
        except OSError:
            self._finish_startup_notification()
            return
        self._launch_path(path)

    def open_file(self, path: str) -> None:
        if os.path.exists(path):
            self._launch_path(path)
        else:
            self._finish_startup_notification()

    # ------------------------------------------------------------------
    # Capture
    # ------------------------------------------------------------------
    def capture(self) -> None:
        self._start_capture(self._on_captured)

    def capture_fullscreen(self, action: str) -> None:
        def done(surface) -> None:
            self._busy = False
            self.handle_export(action, surface, fullscreen=True)

        self._start_capture(done)

    def _start_capture(self, on_success) -> None:
        if self._busy:
            return
        self._busy = True

        def run() -> bool:
            capture_screen(
                None,
                on_success,
                self._end_capture,
                self._on_capture_error,
                on_permission_denied=lambda: self._show_permission_window(on_success),
            )
            return False

        GLib.timeout_add(CAPTURE_DELAY_MS, run)

    def _show_permission_window(self, on_success) -> None:
        win = Adw.ApplicationWindow(application=self)
        win.set_title(APP_NAME)
        win.set_default_size(420, -1)
        win.set_resizable(False)

        content = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=12,
            margin_top=12,
            margin_bottom=24,
            margin_start=24,
            margin_end=24,
            valign=Gtk.Align.CENTER,
        )
        icon = Gtk.Image.new_from_icon_name(APP_ID)
        icon.set_pixel_size(48)
        content.append(icon)

        title_lbl = Gtk.Label(label=_("Screenshot permission required"), wrap=True, justify=Gtk.Justification.CENTER)
        title_lbl.add_css_class("title-2")
        content.append(title_lbl)

        desc_lbl = Gtk.Label(
            label=_("GNOME requires a focused SnapMark window to ask for one-time screenshot permission."),
            wrap=True,
            max_width_chars=40,
            justify=Gtk.Justification.CENTER,
        )
        desc_lbl.add_css_class("dim-label")
        content.append(desc_lbl)

        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12, halign=Gtk.Align.CENTER, margin_top=8)
        cancel_btn = Gtk.Button(label=_("Cancel"))
        grant_btn = Gtk.Button(label=_("Grant permission"))
        grant_btn.add_css_class("suggested-action")
        grant_btn.add_css_class("pill")
        cancel_btn.add_css_class("pill")
        btn_box.append(cancel_btn)
        btn_box.append(grant_btn)
        content.append(btn_box)

        toolbar_view = Adw.ToolbarView()
        toolbar_view.add_top_bar(Adw.HeaderBar())
        toolbar_view.set_content(content)
        win.set_content(toolbar_view)

        state = {"handled": False, "unexport": lambda: None}

        def finish_close() -> None:
            state["unexport"]()
            state["unexport"] = lambda: None
            win.close()

        def on_grant(_btn) -> None:
            grant_btn.set_sensitive(False)

            def on_handle(parent_window: str, unexport) -> None:
                state["unexport"] = unexport

                def on_granted(_first_surface) -> None:
                    state["handled"] = True
                    finish_close()

                    def retake() -> bool:
                        capture_screen(None, on_success, self._end_capture, self._on_capture_error)
                        return False

                    GLib.timeout_add(200, retake)

                def on_cancel() -> None:
                    state["handled"] = True
                    finish_close()
                    self._end_capture()

                def on_denied(_msg: str) -> None:
                    state["handled"] = True
                    finish_close()
                    self._on_capture_error(_("Screenshot permission was denied."))

                capture_screen(None, on_granted, on_cancel, on_denied, parent_window=parent_window)

            export_window_handle(win, on_handle)

        def on_close_req(_win) -> bool:
            state["unexport"]()
            state["unexport"] = lambda: None
            if not state["handled"]:
                state["handled"] = True
                self._end_capture()
            return False

        cancel_btn.connect("clicked", lambda *_a: win.close())
        grant_btn.connect("clicked", on_grant)
        win.connect("close-request", on_close_req)
        win.present()

    def _end_capture(self) -> None:
        self._busy = False

    def _on_capture_error(self, message: str) -> None:
        self._busy = False
        self.notify(_("Screenshot failed"), message, force=True)

    def _on_captured(self, surface) -> None:
        overlay = CaptureOverlay(self, surface, self.config, self.handle_export)
        overlay.connect("close-request", lambda *_a: self._end_capture() or False)
        overlay.present_overlay()

    # ------------------------------------------------------------------
    # Export handling (called by the overlay and by the fullscreen modes)
    # ------------------------------------------------------------------
    def handle_export(self, action: str, surface, fullscreen: bool = False) -> None:
        if action == "copy":
            self._copy(surface, fullscreen)
        elif action == "quick_save":
            self._quick_save(surface)
        elif action == "save":
            GLib.idle_add(self._save_as, surface)
        elif action == "print":
            GLib.idle_add(self._print, surface)

    def _copy(self, surface, fullscreen: bool = False) -> bool:
        try:
            wl_copy = shutil.which("wl-copy") if fullscreen else None
            if wl_copy:
                # A background process has no input serial, so the Wayland
                # compositor may ignore a clipboard set from GTK.
                subprocess.run([wl_copy, "--type", "image/png"], input=surface_to_png_bytes(surface), check=True, timeout=10)
            else:
                copy_surface_to_clipboard(Gdk.Display.get_default(), surface)
        except Exception as exc:  # noqa: BLE001
            self.notify(_("Copy failed"), str(exc), force=True)
            return False
        self.notify(_("Copied to clipboard"), _("The screenshot is ready to paste."))
        return True

    def _quick_save(self, surface) -> None:
        cfg = self.config
        try:
            path = generate_unique_path(cfg.save_dir, cfg.filename_pattern, cfg.image_format)
            save_surface(surface, path, cfg.image_format, cfg.jpeg_quality)
        except Exception as exc:  # noqa: BLE001
            self.notify(_("Save failed"), str(exc), force=True)
            return
        if cfg.copy_after_save:
            copy_surface_to_clipboard(Gdk.Display.get_default(), surface)
        self.notify(_("Screenshot saved"), path.name, folder=str(path.parent), file_path=str(path))

    def _save_as(self, surface) -> bool:
        cfg = self.config
        os.makedirs(cfg.save_dir, exist_ok=True)
        default = generate_unique_path(cfg.save_dir, cfg.filename_pattern, cfg.image_format)

        png = Gtk.FileFilter()
        png.set_name("PNG")
        png.add_mime_type("image/png")
        jpg = Gtk.FileFilter()
        jpg.set_name("JPEG")
        jpg.add_mime_type("image/jpeg")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(png)
        filters.append(jpg)

        dialog = Gtk.FileDialog()
        dialog.set_title(_("Save screenshot"))
        dialog.set_filters(filters)
        dialog.set_default_filter(jpg if normalize_format(cfg.image_format) == "jpg" else png)
        dialog.set_initial_folder(Gio.File.new_for_path(cfg.save_dir))
        dialog.set_initial_name(default.name)

        def done(dlg, result) -> None:
            try:
                target = dlg.save_finish(result).get_path()
            except GLib.Error:
                return  # dismissed
            if not target:
                return
            lower = target.lower()
            if lower.endswith((".jpg", ".jpeg")):
                fmt = "jpg"
            elif lower.endswith(".png"):
                fmt = "png"
            else:
                fmt = normalize_format(cfg.image_format)
                target += "." + fmt
            try:
                save_surface(surface, target, fmt, cfg.jpeg_quality)
            except Exception as exc:  # noqa: BLE001
                self.notify(_("Save failed"), str(exc), force=True)
                return
            if cfg.copy_after_save:
                copy_surface_to_clipboard(Gdk.Display.get_default(), surface)
            path = Path(target)
            self.notify(_("Screenshot saved"), path.name, folder=str(path.parent), file_path=str(path))

        dialog.save(None, None, done)
        return False

    def _print(self, surface) -> bool:
        try:
            print_surface(None, surface)
        except Exception as exc:  # noqa: BLE001
            self.notify(_("Print failed"), str(exc), force=True)
        return False

    # ------------------------------------------------------------------
    # Notifications
    # ------------------------------------------------------------------
    def notify(
        self,
        title: str,
        body: str,
        folder: Optional[str] = None,
        file_path: Optional[str] = None,
        force: bool = False,
    ) -> None:
        if not (self.config.show_notifications or force):
            return
        note = Gio.Notification.new(title)
        note.set_body(body)
        note.set_icon(Gio.ThemedIcon.new(APP_ID))
        if file_path:
            note.set_default_action_and_target("app.open-file", GLib.Variant("s", file_path))
        else:
            note.set_default_action("app.noop")
        if folder:
            note.add_button_with_target(_("Open folder"), "app.open-folder", GLib.Variant("s", folder))
        self.send_notification("snapmark", note)

    # ------------------------------------------------------------------
    # Preferences
    # ------------------------------------------------------------------
    def show_preferences(self) -> None:
        if self._prefs is not None:
            self._prefs.present()
            return
        window = PreferencesWindow(self, self.config, self._on_pref_changed)
        window.connect("close-request", self._on_prefs_closed)
        self._prefs = window
        window.open()

    def _on_prefs_closed(self, window) -> bool:
        if self._prefs is window:
            self._prefs = None
        return False

    def _on_pref_changed(self, key: str) -> None:
        try:
            save_config(self.config)
        except OSError:
            pass
        if key in ("hotkey", "fullscreen_save_enabled", "fullscreen_save_hotkey"):
            hotkey.sync_hotkeys(self.config)
        elif key == "autostart":
            try:
                autostart.set_autostart(self.config.autostart)
            except OSError:
                pass
        elif key == "language":
            setup_i18n(self.config.language)
            if self._tray is not None:
                self._tray.refresh_labels()
            GLib.idle_add(self._reopen_preferences)

    def _reopen_preferences(self) -> bool:
        old = self._prefs
        if old is not None:
            self._prefs = None
            old.close()
        self.show_preferences()
        return False

    # ------------------------------------------------------------------
    # First run
    # ------------------------------------------------------------------
    def _show_first_run(self) -> None:
        if self._first_run_shown:
            return
        self._first_run_shown = True
        key = self.config.hotkey
        conflict = hotkey.has_conflict(key)
        body = _("SnapMark will use the %s key to take screenshots.") % accelerator_label(key)
        if conflict:
            body += "\n\n" + _("GNOME's own screenshot tool currently uses this key. It will be moved to Shift+Print.")

        host = Adw.ApplicationWindow(application=self)
        host.set_title(APP_NAME)
        host.set_default_size(460, 320)
        host.set_content(Gtk.Box())
        dialog = Adw.AlertDialog.new(_("Welcome to SnapMark"), body)
        dialog.add_response("later", _("Not now"))
        dialog.add_response("setup", _("Set up shortcut"))
        dialog.set_response_appearance("setup", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("setup")
        dialog.set_close_response("later")

        def on_response(_dlg, response: str) -> None:
            if response == "setup":
                if conflict:
                    hotkey.resolve_conflict(key)
                hotkey.sync_hotkeys(self.config)
            self.config.first_run_done = True
            try:
                save_config(self.config)
            except OSError:
                pass
            self._first_run_shown = False
            host.close()

        dialog.connect("response", on_response)
        host.present()
        dialog.present(host)
