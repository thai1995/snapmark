"""Preferences dialog (libadwaita)."""

from __future__ import annotations

from datetime import datetime
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from . import hotkey as hotkey_mod
from .config import Config
from .export import normalize_format
from .i18n import _

_MODIFIER_KEYS = {
    Gdk.KEY_Shift_L,
    Gdk.KEY_Shift_R,
    Gdk.KEY_Control_L,
    Gdk.KEY_Control_R,
    Gdk.KEY_Alt_L,
    Gdk.KEY_Alt_R,
    Gdk.KEY_Super_L,
    Gdk.KEY_Super_R,
    Gdk.KEY_Meta_L,
    Gdk.KEY_Meta_R,
    Gdk.KEY_ISO_Level3_Shift,
    Gdk.KEY_Caps_Lock,
}

LANGUAGES = ["auto", "en", "vi"]
FORMATS = ["png", "jpg"]


def accelerator_label(accel: str) -> str:
    """Human readable form of a gsettings accelerator, e.g. ``<Shift>Print`` -> ``Shift+Print``."""
    if not accel:
        return _("Disabled")
    ok, key, mods = Gtk.accelerator_parse(accel)
    if not ok:
        return accel
    return Gtk.accelerator_get_label(key, mods)


def capture_shortcut(parent: Gtk.Widget, on_done: Callable[[str], None]) -> None:
    """Ask the user to press a key combination and report it as an accelerator."""
    dialog = Adw.AlertDialog.new(_("Press a shortcut"), _("Press the new key combination, or Esc to cancel."))
    dialog.add_response("cancel", _("Cancel"))
    dialog.add_response("clear", _("Disable shortcut"))
    dialog.set_response_appearance("clear", Adw.ResponseAppearance.DESTRUCTIVE)
    dialog.set_close_response("cancel")

    def on_key(_ctrl, keyval, _keycode, state):
        if keyval == Gdk.KEY_Escape:
            dialog.force_close()
            return True
        if keyval in _MODIFIER_KEYS:
            return True
        mods = state & Gtk.accelerator_get_default_mod_mask()
        accel = Gtk.accelerator_name(Gdk.keyval_to_lower(keyval), mods)
        dialog.force_close()
        on_done(accel)
        return True

    controller = Gtk.EventControllerKey()
    controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    controller.connect("key-pressed", on_key)
    dialog.add_controller(controller)
    dialog.connect("response", lambda _d, response: on_done("") if response == "clear" else None)
    dialog.present(parent)


class PreferencesDialog(Adw.PreferencesDialog):
    def __init__(self, config: Config, on_changed: Callable[[str], None]):
        super().__init__()
        self.config = config
        self.on_changed = on_changed
        self.set_title(_("Preferences"))

        page = Adw.PreferencesPage()
        self.add(page)

        # ---- Capture & shortcuts ---------------------------------------
        shortcuts = Adw.PreferencesGroup(title=_("Capture and shortcuts"))
        page.add(shortcuts)

        self.hotkey_row = Adw.ActionRow(title=_("Capture shortcut"))
        self.hotkey_value = Gtk.Label(label=accelerator_label(config.hotkey))
        self.hotkey_value.add_css_class("dim-label")
        self.hotkey_change = Gtk.Button(label=_("Change…"), valign=Gtk.Align.CENTER)
        self.hotkey_change.connect("clicked", self._on_change_hotkey)
        self.hotkey_resolve = Gtk.Button(label=_("Free this shortcut"), valign=Gtk.Align.CENTER)
        self.hotkey_resolve.add_css_class("suggested-action")
        self.hotkey_resolve.connect("clicked", self._on_resolve_conflict, "hotkey")
        self.hotkey_row.add_suffix(self.hotkey_value)
        self.hotkey_row.add_suffix(self.hotkey_resolve)
        self.hotkey_row.add_suffix(self.hotkey_change)
        shortcuts.add(self.hotkey_row)

        self.fs_switch = Adw.SwitchRow(
            title=_("Instant fullscreen save"),
            subtitle=_("A second shortcut saves the whole screen without opening the editor"),
            active=config.fullscreen_save_enabled,
        )
        self.fs_switch.connect("notify::active", self._on_fs_toggled)
        shortcuts.add(self.fs_switch)

        self.fs_row = Adw.ActionRow(title=_("Fullscreen save shortcut"))
        self.fs_value = Gtk.Label(label=accelerator_label(config.fullscreen_save_hotkey))
        self.fs_value.add_css_class("dim-label")
        self.fs_change = Gtk.Button(label=_("Change…"), valign=Gtk.Align.CENTER)
        self.fs_change.connect("clicked", self._on_change_fs_hotkey)
        self.fs_resolve = Gtk.Button(label=_("Free this shortcut"), valign=Gtk.Align.CENTER)
        self.fs_resolve.add_css_class("suggested-action")
        self.fs_resolve.connect("clicked", self._on_resolve_conflict, "fullscreen")
        self.fs_row.add_suffix(self.fs_value)
        self.fs_row.add_suffix(self.fs_resolve)
        self.fs_row.add_suffix(self.fs_change)
        shortcuts.add(self.fs_row)

        self.keep_switch = Adw.SwitchRow(
            title=_("Keep selected area position"),
            subtitle=_("Start the next capture with the previous selection"),
            active=config.keep_selection,
        )
        self.keep_switch.connect("notify::active", self._on_keep_toggled)
        shortcuts.add(self.keep_switch)

        self.autostart_switch = Adw.SwitchRow(title=_("Start automatically at login"), active=config.autostart)
        self.autostart_switch.connect("notify::active", self._on_autostart_toggled)
        shortcuts.add(self.autostart_switch)

        # ---- Saving --------------------------------------------------------
        saving = Adw.PreferencesGroup(title=_("Saving"))
        page.add(saving)

        self.folder_row = Adw.ActionRow(title=_("Save folder"), subtitle=config.save_dir)
        self.folder_row.set_subtitle_lines(1)
        choose = Gtk.Button(label=_("Choose…"), valign=Gtk.Align.CENTER)
        choose.connect("clicked", self._on_choose_folder)
        self.folder_row.add_suffix(choose)
        saving.add(self.folder_row)

        self.pattern_row = Adw.EntryRow(title=_("File name pattern"))
        self.pattern_row.set_text(config.filename_pattern)
        self.pattern_row.connect("changed", self._on_pattern_changed)
        saving.add(self.pattern_row)
        self.preview_row = Adw.ActionRow(title=_("Preview"))
        self.preview_row.add_css_class("property")
        saving.add(self.preview_row)

        self.format_row = Adw.ComboRow(title=_("Image format"))
        self.format_row.set_model(Gtk.StringList.new(["PNG", "JPEG"]))
        self.format_row.set_selected(FORMATS.index(normalize_format(config.image_format)))
        self.format_row.connect("notify::selected", self._on_format_changed)
        saving.add(self.format_row)

        self.quality_row = Adw.SpinRow.new_with_range(10, 100, 1)
        self.quality_row.set_title(_("JPEG quality"))
        self.quality_row.set_value(config.jpeg_quality)
        self.quality_row.connect("notify::value", self._on_quality_changed)
        saving.add(self.quality_row)

        self.copy_switch = Adw.SwitchRow(title=_("Copy to clipboard after saving"), active=config.copy_after_save)
        self.copy_switch.connect("notify::active", self._on_copy_toggled)
        saving.add(self.copy_switch)

        # ---- General -----------------------------------------------------------
        general = Adw.PreferencesGroup(title=_("General"))
        page.add(general)

        self.notify_switch = Adw.SwitchRow(title=_("Show notifications"), active=config.show_notifications)
        self.notify_switch.connect("notify::active", self._on_notify_toggled)
        general.add(self.notify_switch)

        self.language_row = Adw.ComboRow(title=_("Language"))
        self.language_row.set_model(Gtk.StringList.new([_("Automatic"), "English", "Tiếng Việt"]))
        self.language_row.set_selected(LANGUAGES.index(config.language) if config.language in LANGUAGES else 0)
        self.language_row.connect("notify::selected", self._on_language_changed)
        general.add(self.language_row)

        self._refresh_all()

    # ------------------------------------------------------------------
    def _refresh_all(self) -> None:
        self._refresh_fs_state()
        self._refresh_conflicts()
        self._refresh_preview()
        self.quality_row.set_sensitive(normalize_format(self.config.image_format) == "jpg")

    def _refresh_fs_state(self) -> None:
        self.fs_row.set_sensitive(self.config.fullscreen_save_enabled)

    def _refresh_conflicts(self) -> None:
        main_conflict = bool(self.config.hotkey) and hotkey_mod.has_conflict(self.config.hotkey)
        self.hotkey_resolve.set_visible(main_conflict)
        self.hotkey_row.set_subtitle(
            _("GNOME's screenshot tool already uses this shortcut") if main_conflict else ""
        )
        fs_conflict = (
            self.config.fullscreen_save_enabled
            and bool(self.config.fullscreen_save_hotkey)
            and hotkey_mod.has_conflict(self.config.fullscreen_save_hotkey)
        )
        self.fs_resolve.set_visible(fs_conflict)
        self.fs_row.set_subtitle(
            _("GNOME's screenshot tool already uses this shortcut") if fs_conflict else ""
        )

    def _refresh_preview(self) -> None:
        ext = normalize_format(self.config.image_format)
        try:
            name = datetime.now().strftime(self.config.filename_pattern)
        except ValueError:
            name = "?"
        self.preview_row.set_subtitle(f"{name}.{ext}")

    # -- shortcuts -----------------------------------------------------
    def _on_change_hotkey(self, _button) -> None:
        def done(accel: str) -> None:
            self.config.hotkey = accel
            self.hotkey_value.set_label(accelerator_label(accel))
            self._refresh_conflicts()
            self.on_changed("hotkey")

        capture_shortcut(self, done)

    def _on_change_fs_hotkey(self, _button) -> None:
        def done(accel: str) -> None:
            self.config.fullscreen_save_hotkey = accel
            self.fs_value.set_label(accelerator_label(accel))
            self._refresh_conflicts()
            self.on_changed("fullscreen_save_hotkey")

        capture_shortcut(self, done)

    def _on_resolve_conflict(self, _button, which: str) -> None:
        binding = self.config.hotkey if which == "hotkey" else self.config.fullscreen_save_hotkey
        hotkey_mod.resolve_conflict(binding)
        self._refresh_conflicts()

    def _on_fs_toggled(self, row, _pspec) -> None:
        self.config.fullscreen_save_enabled = row.get_active()
        self._refresh_fs_state()
        self._refresh_conflicts()
        self.on_changed("fullscreen_save_enabled")

    def _on_keep_toggled(self, row, _pspec) -> None:
        self.config.keep_selection = row.get_active()
        if not row.get_active():
            self.config.last_selection = None
        self.on_changed("keep_selection")

    def _on_autostart_toggled(self, row, _pspec) -> None:
        self.config.autostart = row.get_active()
        self.on_changed("autostart")

    # -- saving ----------------------------------------------------------
    def _on_choose_folder(self, _button) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_title(_("Choose save folder"))
        try:
            dialog.set_initial_folder(Gio.File.new_for_path(self.config.save_dir))
        except GLib.Error:
            pass

        def done(dlg, result):
            try:
                folder = dlg.select_folder_finish(result)
            except GLib.Error:
                return
            path = folder.get_path()
            if path:
                self.config.save_dir = path
                self.folder_row.set_subtitle(path)
                self.on_changed("save_dir")

        dialog.select_folder(self.get_root(), None, done)

    def _on_pattern_changed(self, row) -> None:
        text = row.get_text()
        if text.strip():
            self.config.filename_pattern = text
            self._refresh_preview()
            self.on_changed("filename_pattern")

    def _on_format_changed(self, row, _pspec) -> None:
        self.config.image_format = FORMATS[row.get_selected()]
        self.quality_row.set_sensitive(self.config.image_format == "jpg")
        self._refresh_preview()
        self.on_changed("image_format")

    def _on_quality_changed(self, row, _pspec) -> None:
        self.config.jpeg_quality = int(row.get_value())
        self.on_changed("jpeg_quality")

    def _on_copy_toggled(self, row, _pspec) -> None:
        self.config.copy_after_save = row.get_active()
        self.on_changed("copy_after_save")

    # -- general -----------------------------------------------------------
    def _on_notify_toggled(self, row, _pspec) -> None:
        self.config.show_notifications = row.get_active()
        self.on_changed("show_notifications")

    def _on_language_changed(self, row, _pspec) -> None:
        language = LANGUAGES[row.get_selected()]
        if language != self.config.language:
            self.config.language = language
            self.on_changed("language")


class PreferencesWindow(Adw.ApplicationWindow):
    """Plain host window so the dialog works as a standalone settings window."""

    def __init__(self, app, config: Config, on_changed: Callable[[str], None]):
        super().__init__(application=app)
        self.set_title(_("SnapMark Preferences"))
        self.set_default_size(640, 720)
        self.set_content(Gtk.Box())
        self.config = config
        self._outer_changed = on_changed
        self.dialog = PreferencesDialog(config, self._on_changed)
        self.dialog.connect("closed", lambda *_a: self.close())

    def _on_changed(self, key: str) -> None:
        self._outer_changed(key)

    def open(self) -> None:
        self.present()
        self.dialog.present(self)
