"""Makes the project root importable when tests run from any directory."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for path in (ROOT, ROOT / "packaging"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))


def _has_gi_cairo() -> bool:
    try:
        import gi

        gi.require_foreign("cairo")
        return True
    except Exception:  # python3-gi-cairo is not installed
        return False


HAS_GI_CAIRO = _has_gi_cairo()
