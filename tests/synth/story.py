"""The start of a synthetic compiled Osiris story (``StorySave.bin``): header, types, enums, DIV
objects and the function table, then junk where the rules would be."""

from __future__ import annotations

import struct
from collections.abc import Iterable

EVENT, QUERY, CALL = 1, 2, 3
TYPES = {"INTEGER": 1, "REAL": 3, "STRING": 4, "GUIDSTRING": 5, "CHARACTER": 6}


def _name(text: str) -> bytes:
    return bytes(b ^ 0xAD for b in text.encode() + b"\0")


def story_bytes(
    functions: Iterable[tuple[str, int, tuple[str, ...]]], version: tuple[int, int] = (1, 15)
) -> bytes:
    """``functions``: name, kind, parameter types (names of :data:`TYPES`)."""
    out = b"\0Osiris save file dd. 01/01/26 00:00:00. Version 1.8.\0"
    out += bytes([*version, 0, 0]) + b"1.0.0.0".ljust(128, b"\0") + struct.pack("<I", 0)
    out += struct.pack("<I", len(TYPES))
    for name, index in TYPES.items():
        out += _name(name) + bytes([index, 0])
    out += struct.pack("<I", 1) + struct.pack("<HI", 40, 2)
    for i, name in enumerate(("No", "Yes")):
        out += _name(name) + struct.pack("<Q", i)
    out += struct.pack("<I", 1) + _name("obj") + b"\1" + bytes(16)
    rows = list(functions)
    out += struct.pack("<I", len(rows))
    for name, kind, params in rows:
        out += struct.pack("<4IB4I", 0, 0, 0, 0, kind, 0, 0, 0, 0) + _name(name)
        out += struct.pack("<I", 1) + b"\0" + bytes([len(params)])
        out += b"".join(struct.pack("<H", TYPES.get(p, 99)) for p in params)
    return out + b"rules and databases"
