"""Persistent user configuration stored as JSON."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Optional


def default_save_dir() -> str:
    pictures = None
    try:
        from gi.repository import GLib

        pictures = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
    except Exception:  # pragma: no cover - GLib always present in practice
        pictures = None
    if not pictures:
        pictures = os.path.join(os.path.expanduser("~"), "Pictures")
    return os.path.join(pictures, "SnapMark")


@dataclass
class Config:
    hotkey: str = "Print"
    fullscreen_save_enabled: bool = False
    fullscreen_save_hotkey: str = "<Shift>Print"
    save_dir: str = field(default_factory=default_save_dir)
    filename_pattern: str = "Screenshot_%Y-%m-%d_%H-%M-%S"
    image_format: str = "png"
    jpeg_quality: int = 92
    copy_after_save: bool = False
    keep_selection: bool = False
    last_selection: Optional[list] = None
    show_notifications: bool = True
    autostart: bool = False
    language: str = "auto"
    default_color: str = "#e53935"
    default_line_width: int = 3
    default_font_size: int = 18
    first_run_done: bool = False

    def normalize(self) -> "Config":
        """Clamp / repair values so that a hand-edited file cannot break the app."""
        defaults = Config()
        if self.image_format not in ("png", "jpg"):
            self.image_format = "png"
        if self.language not in ("auto", "en", "vi"):
            self.language = "auto"
        self.jpeg_quality = _clamp_int(self.jpeg_quality, 10, 100, defaults.jpeg_quality)
        self.default_line_width = _clamp_int(self.default_line_width, 1, 100, 3)
        self.default_font_size = _clamp_int(self.default_font_size, 1, 100, 18)
        if not isinstance(self.hotkey, str) or not self.hotkey:
            self.hotkey = defaults.hotkey
        if not isinstance(self.fullscreen_save_hotkey, str):
            self.fullscreen_save_hotkey = defaults.fullscreen_save_hotkey
        if not isinstance(self.save_dir, str) or not self.save_dir:
            self.save_dir = defaults.save_dir
        if not isinstance(self.filename_pattern, str) or not self.filename_pattern.strip():
            self.filename_pattern = defaults.filename_pattern
        if not isinstance(self.default_color, str) or not self.default_color.startswith("#"):
            self.default_color = defaults.default_color
        sel = self.last_selection
        if not (
            isinstance(sel, (list, tuple))
            and len(sel) == 4
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in sel)
            and sel[2] > 0
            and sel[3] > 0
        ):
            self.last_selection = None
        else:
            self.last_selection = [int(v) for v in sel]
        for name in (
            "fullscreen_save_enabled",
            "copy_after_save",
            "keep_selection",
            "show_notifications",
            "autostart",
            "first_run_done",
        ):
            setattr(self, name, bool(getattr(self, name)))
        return self


def _clamp_int(value, low: int, high: int, default: int) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return max(low, min(high, int(value)))


def get_config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return Path(base) / "snapmark" / "config.json"


def load_config(path: Optional[os.PathLike] = None) -> Config:
    path = Path(path) if path else get_config_path()
    cfg = Config()
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return cfg.normalize()
    if isinstance(data, dict):
        known = {f.name for f in fields(Config)}
        for key, value in data.items():
            if key in known:
                setattr(cfg, key, value)
    return cfg.normalize()


def save_config(cfg: Config, path: Optional[os.PathLike] = None) -> None:
    path = Path(path) if path else get_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".config-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(asdict(cfg), fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
