"""Start-at-login support through an XDG autostart desktop entry."""

from __future__ import annotations

import os
import shlex
import shutil
import sys
from pathlib import Path

from . import APP_ID, APP_NAME


def autostart_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return Path(base) / "autostart" / f"{APP_ID}.desktop"


def _desktop_quote(arg: str) -> str:
    """Quote one argument for a desktop-entry Exec line."""
    if not any(ch in arg for ch in ' \t"\'\\><~|&;$*?#()`'):
        return arg
    escaped = arg.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    return f'"{escaped}"'


def _exec_line() -> str:
    installed = shutil.which("snapmark")
    if installed:
        return f"{_desktop_quote(installed)} --background"
    repo_root = str(Path(__file__).resolve().parent.parent)
    return (
        f"env {_desktop_quote('PYTHONPATH=' + repo_root)} "
        f"{_desktop_quote(sys.executable)} -m snapmark --background"
    )


def is_autostart_enabled() -> bool:
    return autostart_path().exists()


def set_autostart(enabled: bool) -> None:
    path = autostart_path()
    if not enabled:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={APP_NAME}\n"
        "Comment=Screenshot and annotation tool\n"
        f"Exec={_exec_line()}\n"
        f"Icon={APP_ID}\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n"
        "NoDisplay=true\n",
        encoding="utf-8",
    )
