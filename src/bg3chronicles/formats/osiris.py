"""Reader for the function table of a compiled Osiris story (``StorySave.bin`` in a save).

Only the start of the file is read: header, types, enums, DIV objects and functions, which is
where the game declares its events, queries, calls, databases and procedures with their
parameters. The rest (the rules and the databases' content, almost all of the file) is left alone.

Layout, little endian (format 1.15, the one of every save checked, December 2025 to December
2026)::

    u8 0, "Osiris save file dd. ...\\0", u8 major, u8 minor, u8 big endian, u8 unused,
    char[128] story version, u32 debug flags            # plain; from here strings are XOR 0xAD
    u32 n, n x (name, u8 index, u8 alias)                # types
    u32 n, n x (u16 type, u32 m, m x (name, u64 value))  # enums
    u32 n, n x (name, u8 type, u32[4])                   # DIV objects
    u32 n, n x (u32 line, u32 conditions, u32 actions, u32 node, u8 kind, u32[4], name,
                u32 m, u8[m] out mask, u8 p, u16[p] parameter types)   # functions

Another version, or bytes that do not fit the layout, raise :class:`OsirisError`: after a game
patch an unreadable table must not look like a table without functions.
"""

from __future__ import annotations

import dataclasses
import struct

VERSION = (1, 15)
EVENT, QUERY, CALL, DATABASE, PROC, SYS_QUERY, SYS_CALL, USER_QUERY = range(1, 9)

_XOR = bytes(i ^ 0xAD for i in range(256))
_VERSION_BYTES = 128
_MAX_PARAMS = 64
_MAX_NAME = 1024


class OsirisError(ValueError):
    """The story's function table cannot be read."""


@dataclasses.dataclass(frozen=True)
class Function:
    name: str
    kind: int  # EVENT, QUERY, ...
    params: tuple[str, ...]  # the types' names

    @property
    def arity(self) -> int:
        return len(self.params)


class _Reader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0
        self.scrambled = False

    def skip(self, size: int) -> None:
        if size > len(self.data) - self.pos:
            raise OsirisError("the story ends early")
        self.pos += size

    def number(self, fmt: struct.Struct) -> int:
        start = self.pos
        self.skip(fmt.size)
        return int(fmt.unpack_from(self.data, start)[0])

    def u8(self) -> int:
        return self.number(_U8)

    def u16(self) -> int:
        return self.number(_U16)

    def u32(self) -> int:
        return self.number(_U32)

    def text(self) -> str:
        start = self.pos
        end = self.data.find(b"\xad" if self.scrambled else b"\0", start, start + _MAX_NAME)
        if end < 0:
            raise OsirisError(f"no name at byte {start}")
        self.pos = end + 1
        raw = self.data[start:end]
        try:
            return (raw.translate(_XOR) if self.scrambled else raw).decode("utf-8")
        except UnicodeDecodeError as err:
            raise OsirisError(f"no name at byte {start}") from err


_U8, _U16, _U32 = struct.Struct("<B"), struct.Struct("<H"), struct.Struct("<I")


def read_functions(data: bytes) -> list[Function]:
    """The functions declared by the story, in file order."""
    r = _Reader(data)
    r.skip(1)
    title = r.text()
    if not title.startswith("Osiris save file"):
        raise OsirisError("not an Osiris story")
    version = (r.u8(), r.u8())
    if version != VERSION:
        raise OsirisError(f"story format {version[0]}.{version[1]}")
    if r.u8():
        raise OsirisError("big endian story")
    r.skip(1 + _VERSION_BYTES + 4)
    r.scrambled = True

    types: dict[int, str] = {}
    for _ in range(r.u32()):
        name = r.text()
        types[r.u8()] = name
        r.skip(1)
    for _ in range(r.u32()):
        r.skip(2)
        for _ in range(r.u32()):
            r.text()
            r.skip(8)
    for _ in range(r.u32()):
        r.text()
        r.skip(1 + 16)

    out = []
    for _ in range(r.u32()):
        r.skip(16)
        kind = r.u8()
        if not EVENT <= kind <= USER_QUERY:
            raise OsirisError(f"function of kind {kind} at byte {r.pos - 1}")
        r.skip(16)
        name = r.text()
        r.skip(r.u32())
        count = r.u8()
        if not name or count > _MAX_PARAMS:
            raise OsirisError(f"no function at byte {r.pos - 1}")
        numbers = [r.u16() for _ in range(count)]
        out.append(Function(name, kind, tuple(types.get(n, str(n)) for n in numbers)))
    if not out:
        raise OsirisError("the story declares no function")
    return out
