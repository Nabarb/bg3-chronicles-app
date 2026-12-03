"""Reader for the LSMF block ("NewAge") of BG3 saves: the serialized ECS world.

Layout (after LennardF1989/BG3-ImHex-Patterns ``lsmf.pat``, adjusted by inspection):

- header, 48 bytes: magic ``LSMF``, u32 version, u64 hash, u64 blockOffset, u64 blockSize,
  u32 nameBlockSize, u16 numComponents, u16 ?, u64 ?
- every offset below is relative to ``BASE`` = 48
- names block at blockOffset (concatenated, no separators)
- component table at blockOffset + nameBlockSize, 48 bytes each: u64 nameOffset, u32 nameSize,
  u32 ?, u64 hash, u32 structSize, u32 version, u64 numElements, u64 dataOffset
- component data: numElements * structSize bytes at dataOffset (fixed part; variable data such
  as strings and arrays lives elsewhere and is referenced by u64 offsets).
"""

from __future__ import annotations

import struct
from collections.abc import Iterator
from dataclasses import dataclass

from bg3chronicles.formats.lsf import larian_guid

BASE = 48
NONE = 0xFFFFFFFFFFFFFFFF


@dataclass(frozen=True)
class Component:
    name: str
    size: int
    version: int
    count: int
    offset: int
    unk: int
    index: int


class LSMF:
    def __init__(self, b: bytes) -> None:
        self.b = b
        (magic, self.version, self.hash, self.bo, self.bs, self.nbs, self.nc, _, _) = (
            struct.unpack_from("<4sIQQQIHHQ", b, 0)
        )
        if magic != b"LSMF":
            raise ValueError(f"not an LSMF block: {magic!r}")
        self.comps: dict[str, Component] = {}
        self.order: list[Component] = []
        t = BASE + self.bo + self.nbs
        for i in range(self.nc):
            no, ns, unk, _h, ss, ver, ne, do = struct.unpack_from("<QIIQIIQQ", b, t + i * 48)
            start = BASE + self.bo + no
            name = b[start : start + ns].decode("ascii", "replace")
            c = Component(name, ss, ver, ne, do, unk, i)
            self.comps[name] = c
            self.order.append(c)

    def rows(self, name: str) -> Iterator[bytes]:
        c = self.comps[name]
        for k in range(c.count):
            o = BASE + c.offset + k * c.size
            yield self.b[o : o + c.size]

    def at(self, off: int, n: int) -> bytes:
        return self.b[BASE + off : BASE + off + n]

    def guid(self, raw: bytes) -> str:
        return larian_guid(raw)

    def string(self, row: bytes, pos: int) -> str | None:
        """String view: u64 offset, u32 size, u32 ?"""
        off, n, _ = struct.unpack_from("<QII", row, pos)
        if off == NONE or n == 0 or n > 4096:
            return None
        return self.at(off, n).split(b"\0")[0].decode("utf-8", "replace")

    def entities(self) -> list[str]:
        return [self.guid(r) for r in self.rows("core.v0.EntityId")]
