#!/usr/bin/env python3
"""Extract every ``_("...")`` string from snapmark/*.py into po/snapmark.pot.

Stand-in for ``xgettext`` (which may not be installed).
Usage: extract_pot.py [OUTPUT.pot]
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent


def extract(package_dir: Path = ROOT / "snapmark") -> Dict[str, List[Tuple[str, int]]]:
    found: Dict[str, List[Tuple[str, int]]] = {}
    for path in sorted(package_dir.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "_"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                rel = str(path.relative_to(ROOT))
                found.setdefault(node.args[0].value, []).append((rel, node.lineno))
    return found


def render_pot(found: Dict[str, List[Tuple[str, int]]]) -> str:
    lines = [
        "# SnapMark translation template.",
        "# This file is distributed under the same license as the SnapMark package.",
        "#",
        'msgid ""',
        'msgstr ""',
        '"Project-Id-Version: snapmark 0.1.0\\n"',
        '"MIME-Version: 1.0\\n"',
        '"Content-Type: text/plain; charset=UTF-8\\n"',
        '"Content-Transfer-Encoding: 8bit\\n"',
        "",
    ]
    for msgid in sorted(found):
        refs = " ".join(f"{f}:{n}" for f, n in sorted(set(found[msgid])))
        lines.append(f"#: {refs}")
        if "%s" in msgid or "%d" in msgid:
            lines.append("#, python-format")
        lines.append(f"msgid {json.dumps(msgid, ensure_ascii=False)}")
        lines.append('msgstr ""')
        lines.append("")
    return "\n".join(lines)


def main(argv) -> int:
    out = Path(argv[1]) if len(argv) > 1 else ROOT / "po" / "snapmark.pot"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_pot(extract()), encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
