"""GNOME custom keyboard shortcuts (via gsettings) for SnapMark."""

from __future__ import annotations

import os
import shlex
import shutil
import sys
from pathlib import Path
from typing import List, Optional

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio

MEDIA_KEYS = "org.gnome.settings-daemon.plugins.media-keys"
CUSTOM_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
SHELL_KEYS = "org.gnome.shell.keybindings"
BASE_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"
CAPTURE_PATH = BASE_PATH + "snapmark/"
FULLSCREEN_PATH = BASE_PATH + "snapmark-fullscreen-save/"
FALLBACK_SCREENSHOT_BINDING = "<Shift>Print"


def _schema_available(schema_id: str) -> bool:
    source = Gio.SettingsSchemaSource.get_default()
    return source is not None and source.lookup(schema_id, True) is not None


def available() -> bool:
    return _schema_available(MEDIA_KEYS) and _schema_available(CUSTOM_SCHEMA)


def command_for(flag: str) -> str:
    """Shell command that runs SnapMark with ``flag`` (installed or from source)."""
    installed = shutil.which("snapmark")
    if installed:
        return f"{installed} {flag}"
    repo_root = str(Path(__file__).resolve().parent.parent)
    return f"env PYTHONPATH={shlex.quote(repo_root)} {shlex.quote(sys.executable)} -m snapmark {flag}"


def _get_list(settings: Gio.Settings) -> List[str]:
    return list(settings.get_strv("custom-keybindings"))


def _set_binding(path: str, name: str, command: str, binding: str) -> None:
    media = Gio.Settings.new(MEDIA_KEYS)
    paths = _get_list(media)
    if path not in paths:
        paths.append(path)
        media.set_strv("custom-keybindings", paths)
    custom = Gio.Settings.new_with_path(CUSTOM_SCHEMA, path)
    custom.set_string("name", name)
    custom.set_string("command", command)
    custom.set_string("binding", binding)
    Gio.Settings.sync()


def _remove_binding(path: str) -> None:
    media = Gio.Settings.new(MEDIA_KEYS)
    paths = _get_list(media)
    if path in paths:
        paths.remove(path)
        media.set_strv("custom-keybindings", paths)
    custom = Gio.Settings.new_with_path(CUSTOM_SCHEMA, path)
    for key in ("name", "command", "binding"):
        custom.reset(key)
    Gio.Settings.sync()


def sync_hotkeys(config) -> bool:
    """Make GNOME's custom shortcuts match the configuration. Returns False if unavailable."""
    if not available():
        return False
    try:
        if config.hotkey:
            _set_binding(CAPTURE_PATH, "SnapMark Capture", command_for("--capture"), config.hotkey)
        else:
            _remove_binding(CAPTURE_PATH)
        if config.fullscreen_save_enabled and config.fullscreen_save_hotkey:
            _set_binding(
                FULLSCREEN_PATH,
                "SnapMark Save Fullscreen",
                command_for("--fullscreen-save"),
                config.fullscreen_save_hotkey,
            )
        else:
            _remove_binding(FULLSCREEN_PATH)
    except Exception:  # noqa: BLE001 - gsettings problems must never crash the app
        return False
    return True


def remove_hotkeys() -> None:
    if available():
        _remove_binding(CAPTURE_PATH)
        _remove_binding(FULLSCREEN_PATH)


def _shell_settings() -> Optional[Gio.Settings]:
    return Gio.Settings.new(SHELL_KEYS) if _schema_available(SHELL_KEYS) else None


def gnome_screenshot_bindings() -> List[str]:
    settings = _shell_settings()
    return list(settings.get_strv("show-screenshot-ui")) if settings else []


def has_conflict(binding: str) -> bool:
    """True if GNOME's built-in screenshot UI is bound to ``binding``."""
    return binding in gnome_screenshot_bindings()


def has_print_conflict() -> bool:
    return has_conflict("Print")


def resolve_conflict(binding: str, fallback: str = FALLBACK_SCREENSHOT_BINDING) -> bool:
    """Move GNOME's screenshot UI from ``binding`` to ``fallback`` (or unbind it)."""
    settings = _shell_settings()
    if settings is None:
        return False
    bindings = [b for b in settings.get_strv("show-screenshot-ui") if b != binding]
    if fallback and fallback != binding and fallback not in bindings:
        bindings.append(fallback)
    settings.set_strv("show-screenshot-ui", bindings)
    Gio.Settings.sync()
    return True


def resolve_print_conflict(fallback_binding: str = FALLBACK_SCREENSHOT_BINDING) -> bool:
    return resolve_conflict("Print", fallback_binding)
