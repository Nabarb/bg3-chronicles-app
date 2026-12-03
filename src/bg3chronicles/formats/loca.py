"""Reader for Larian ``.loca`` localization files, alone or inside a localization ``.pak``."""

from __future__ import annotations

import os
import struct
from pathlib import Path

from bg3chronicles.formats.lspk import Package


def parse_loca(b: bytes) -> dict[str, str]:
    """Map each handle to its text."""
    if b[:4] != b"LOCA":
        raise ValueError("not a LOCA file")
    n, text_offset = struct.unpack_from("<II", b, 4)
    out: dict[str, str] = {}
    p, o = 12, text_offset
    for _ in range(n):
        key = b[p : p + 64].split(b"\0")[0].decode()
        _ver, ln = struct.unpack_from("<HI", b, p + 64)
        p += 70
        out[key] = b[o : o + ln].rstrip(b"\0").decode("utf-8", "replace")
        o += ln
    return out


def load(path: str | os.PathLike[str]) -> dict[str, str]:
    """Load a ``.loca`` file, or the largest entry of a localization ``.pak``."""
    path = Path(path)
    if path.suffix == ".loca":
        return parse_loca(path.read_bytes())
    with Package(path) as pkg:
        big = max(pkg.entries, key=lambda e: e.size)
        return parse_loca(pkg.read(big))
