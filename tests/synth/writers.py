"""Minimal writers for LSPK, LSF, LOCA and LSMF, the inverse of the readers in
``bg3chronicles.formats``. They produce only what the readers need, with options that reach
every branch of the readers (header versions, node layouts, compression methods).
"""

from __future__ import annotations

import struct
import uuid
import zlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import lz4.block
import lz4.frame
import zstandard

# --------------------------------------------------------------------------- compression


def pack(data: bytes, method: int, lz4_frame: bool = False) -> bytes:
    if method == 0:
        return data
    if method == 1:
        return zlib.compress(data)
    if method == 2:
        if lz4_frame:
            return lz4.frame.compress(
                data, block_size=lz4.frame.BLOCKSIZE_MAX64KB, block_linked=True
            )
        return lz4.block.compress(data, store_size=False)
    if method == 3:
        return zstandard.ZstdCompressor().compress(data)
    raise ValueError(method)


# --------------------------------------------------------------------------- LSPK


def lspk_bytes(files: dict[str, tuple[bytes, int]]) -> bytes:
    """LSPK v18 package: name -> (data, method). The file table is LZ4-compressed."""
    body = bytearray()
    table = bytearray()
    offset = 40
    for name, (data, method) in files.items():
        packed = pack(data, method)
        table += name.encode().ljust(256, b"\0")
        table += struct.pack(
            "<IHBBII",
            offset & 0xFFFFFFFF,
            offset >> 32,
            0,
            method,
            len(packed),
            len(data) if method else 0,
        )
        body += packed
        offset += len(packed)
    ctable = lz4.block.compress(bytes(table), store_size=False)
    header = b"LSPK" + struct.pack("<IQI", 18, offset, 0) + bytes(20)
    return header + bytes(body) + struct.pack("<II", len(files), len(ctable)) + ctable


# --------------------------------------------------------------------------- LOCA


def loca_bytes(entries: dict[str, str]) -> bytes:
    texts = [t.encode() + b"\0" for t in entries.values()]
    header = bytearray()
    for key, text in zip(entries, texts, strict=True):
        header += key.encode().ljust(64, b"\0") + struct.pack("<HI", 1, len(text))
    toff = 12 + len(header)
    return b"LOCA" + struct.pack("<II", len(entries), toff) + bytes(header) + b"".join(texts)


# --------------------------------------------------------------------------- LSF


def larian_guid_bytes(g: str) -> bytes:
    """Inverse of ``lsf.larian_guid``."""
    raw = bytearray(uuid.UUID(g).bytes_le)
    for k in range(8, 16, 2):
        raw[k], raw[k + 1] = raw[k + 1], raw[k]
    return bytes(raw)


def encode_value(t: int, v: Any) -> bytes:
    """Encode ``v`` as LSF attribute type ``t`` (the inverse of ``lsf.parse_value``)."""
    fixed = {1: "<B", 2: "<h", 3: "<H", 4: "<i", 5: "<I", 6: "<f", 7: "<d", 19: "<B", 24: "<Q",
             26: "<q", 27: "<b", 32: "<Q"}  # fmt: skip
    if t in fixed:
        return struct.pack(fixed[t], v)
    if t in (8, 9, 10):
        return struct.pack(f"<{len(v)}i", *v)
    if 11 <= t <= 18:
        return struct.pack(f"<{len(v)}f", *v)
    if t in (20, 21, 22, 23, 29, 30):
        return str(v).encode() + b"\0"
    if t == 31:
        return larian_guid_bytes(v)
    if t in (28, 33):
        handle, version = v
        h = handle.encode() + b"\0"
        return struct.pack("<Hi", version, len(h)) + h
    return bytes(v)  # 25 (raw buffer) and unknown types


@dataclass
class N:
    """LSF node for the writer: ``attrs`` maps a name to ``(type, value)``."""

    name: str
    attrs: dict[str, tuple[int, Any]] = field(default_factory=dict)
    children: list[N] = field(default_factory=list)


def _flatten(roots: list[N]) -> Iterator[tuple[N, int]]:
    """Pre-order walk yielding (node, parent index)."""
    out: list[tuple[N, int]] = []

    def walk(n: N, parent: int) -> None:
        out.append((n, parent))
        me = len(out) - 1
        for c in n.children:
            walk(c, me)

    for r in roots:
        walk(r, -1)
    return iter(out)


def lsf_bytes(
    roots: list[N],
    version: int = 7,
    extended: bool = True,
    method: int = 0,
    lz4_frame: bool = False,
    store: bool = False,
    buckets: int = 3,
) -> bytes:
    """Write an LSF file.

    ``extended`` picks the V3 node/attribute layout (16-byte entries with sibling links) instead
    of V2. ``store`` writes the sections uncompressed (csize 0) even when ``method`` is set.
    """
    flat = list(_flatten(roots))
    strings: list[str] = []
    for n, _ in flat:
        for s in (n.name, *n.attrs):
            if s not in strings:
                strings.append(s)
    table: list[list[str]] = [[] for _ in range(buckets)]
    handle: dict[str, int] = {}
    for i, s in enumerate(strings):
        b = i % buckets
        handle[s] = (b << 16) | len(table[b])
        table[b].append(s)
    names = bytearray(struct.pack("<I", buckets))
    for bucket in table:
        names += struct.pack("<H", len(bucket))
        for s in bucket:
            raw = s.encode()
            names += struct.pack("<H", len(raw)) + raw

    nodes = bytearray()
    attrs = bytearray()
    values = bytearray()
    attr_index = 0
    sibling: dict[int, int] = {}
    last_child: dict[int, int] = {}
    for i, (_, parent) in enumerate(flat):
        if parent in last_child:
            sibling[last_child[parent]] = i
        last_child[parent] = i
    for i, (n, parent) in enumerate(flat):
        count = len(n.attrs)
        first = attr_index if count else -1
        if extended:
            nodes += struct.pack(
                "<IiiI", handle[n.name], parent, sibling.get(i, -1), first & 0xFFFFFFFF
            )
        else:
            nodes += struct.pack("<Iii", handle[n.name], first, parent)
        for k, (an, (t, v)) in enumerate(n.attrs.items()):
            raw = encode_value(t, v)
            tl = t | (len(raw) << 6)
            if extended:
                nxt = attr_index + 1 if k < count - 1 else -1
                attrs += struct.pack("<IIiI", handle[an], tl, nxt, len(values))
            else:
                attrs += struct.pack("<IIi", handle[an], tl, i)
            values += raw
            attr_index += 1

    sections = []
    for raw in (bytes(names), bytes(nodes), bytes(attrs), bytes(values)):
        if not raw or store or method == 0:
            sections.append((len(raw), 0, raw))
        else:
            c = pack(raw, method, lz4_frame)
            sections.append((len(raw), len(c), c))
    sizes = [x for u, c, _ in sections for x in (u, c)]
    fmt = 1 if extended else 0
    if version >= 6:
        su, sc, *rest = sizes
        header = struct.pack("<10IBBHI", su, sc, 0, 0, *rest, method, 0, 0, fmt)
    else:
        header = struct.pack("<8IBBHI", *sizes, method, 0, 0, fmt)
    body = b"".join(d for _, _, d in sections)
    return b"LSOF" + struct.pack("<IQ", version, 0x0004_0001_0000_0000) + header + body


# --------------------------------------------------------------------------- LSMF

LSMF_BASE = 48
NONE = 0xFFFFFFFFFFFFFFFF


class LsmfBuilder:
    """Build an LSMF block. Offsets returned by :meth:`put` are relative to ``LSMF_BASE``."""

    def __init__(self) -> None:
        self.heap = bytearray(8)  # offset 0 stays unused
        self.comps: list[tuple[str, int, int, int, int]] = []

    def put(self, data: bytes) -> int:
        off = len(self.heap)
        self.heap += data
        self.heap += bytes(-len(self.heap) % 8)
        return off

    def component(self, name: str, rows: list[bytes], size: int, version: int = 0) -> int:
        """Add a component table entry; returns its index (used by owner maps)."""
        data = b"".join(r.ljust(size, b"\0") for r in rows)
        off = self.put(data) if rows else 0
        self.comps.append((name, size, version, len(rows), off))
        return len(self.comps) - 1

    def build(self) -> bytes:
        names = b"".join(c[0].encode() for c in self.comps)
        bo = self.put(names)
        table = bytearray()
        no = 0
        for name, size, version, count, off in self.comps:
            table += struct.pack("<QIIQIIQQ", no, len(name), 0, 0x1234, size, version, count, off)
            no += len(name)
        # the table must follow the names block directly
        self.heap = self.heap[: bo + len(names)]
        self.heap += table
        header = struct.pack(
            "<4sIQQQIHHQ", b"LSMF", 1, 0xABCD, bo, len(self.heap), len(names), len(self.comps), 0, 0
        )
        assert len(header) == LSMF_BASE
        return header + bytes(self.heap)
