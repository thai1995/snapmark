#!/usr/bin/env python3
"""Compile a .po file into a GNU .mo file.

Uses ``msgfmt`` when it is installed and falls back to a small pure-Python
compiler otherwise, so builds work on a bare system.

Usage: compile_mo.py INPUT.po OUTPUT.mo
"""

from __future__ import annotations

import array
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from typing import Dict


def parse_po(text: str) -> Dict[str, str]:
    """Parse a .po file into ``{msgid: msgstr}`` (fuzzy / untranslated entries skipped)."""
    messages: Dict[str, str] = {}
    section = None  # "id" | "str" | None
    msgid = msgstr = ""
    fuzzy = False
    pending_fuzzy = False

    def flush() -> None:
        nonlocal msgid, msgstr, fuzzy
        if section is not None and (msgstr or msgid == "") and not fuzzy:
            messages[msgid] = msgstr
        msgid = msgstr = ""
        fuzzy = False

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            if line.startswith("#,") and "fuzzy" in line:
                if section == "str":
                    flush()
                    section = None
                pending_fuzzy = True
            elif section == "str":
                flush()
                section = None
            continue
        if line.startswith("msgid "):
            if section == "str":
                flush()
            section = "id"
            fuzzy = pending_fuzzy
            pending_fuzzy = False
            msgid = json.loads(line[6:].strip())
            msgstr = ""
        elif line.startswith("msgstr "):
            section = "str"
            msgstr = json.loads(line[7:].strip())
        elif line.startswith('"'):
            value = json.loads(line)
            if section == "id":
                msgid += value
            elif section == "str":
                msgstr += value
    if section == "str":
        flush()
    return messages


def write_mo(messages: Dict[str, str], out_path: Path) -> None:
    items = sorted(((k.encode("utf-8"), v.encode("utf-8")) for k, v in messages.items()), key=lambda kv: kv[0])
    ids = b""
    strs = b""
    offsets = []
    for key, value in items:
        offsets.append((len(ids), len(key), len(strs), len(value)))
        ids += key + b"\0"
        strs += value + b"\0"
    count = len(items)
    keystart = 7 * 4 + 16 * count
    valuestart = keystart + len(ids)
    koffsets = []
    voffsets = []
    for o1, l1, o2, l2 in offsets:
        koffsets += [l1, o1 + keystart]
        voffsets += [l2, o2 + valuestart]
    header = struct.pack("Iiiiiii", 0x950412DE, 0, count, 7 * 4, 7 * 4 + count * 8, 0, 0)
    table = array.array("i", koffsets + voffsets)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(header + table.tobytes() + ids + strs)


def compile_po(po_path, mo_path, use_msgfmt: bool = True) -> None:
    po_path, mo_path = Path(po_path), Path(mo_path)
    mo_path.parent.mkdir(parents=True, exist_ok=True)
    msgfmt = shutil.which("msgfmt") if use_msgfmt else None
    if msgfmt:
        subprocess.run([msgfmt, "-o", str(mo_path), str(po_path)], check=True)
        return
    write_mo(parse_po(po_path.read_text(encoding="utf-8")), mo_path)


def main(argv) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    compile_po(argv[1], argv[2])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
