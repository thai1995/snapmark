"""Entry point: ``python3 -m snapmark [--capture | --preferences | ...]``."""

from __future__ import annotations

import sys

from . import APP_NAME, __version__


def main(argv=None) -> int:
    args = list(sys.argv if argv is None else argv)
    if "--version" in args[1:]:
        print(f"{APP_NAME} {__version__}")
        return 0
    import gi

    try:
        gi.require_foreign("cairo")
    except Exception:  # noqa: BLE001 - python3-gi-cairo is missing
        sys.stderr.write(
            f"{APP_NAME} needs the 'python3-gi-cairo' package.\n"
            "Install it with:  sudo apt install python3-gi-cairo\n"
        )
        return 1
    from .app import SnapMarkApp

    return SnapMarkApp().run(args)


if __name__ == "__main__":
    sys.exit(main())
