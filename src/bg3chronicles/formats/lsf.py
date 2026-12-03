"""Reader for LSF (Larian binary resource) files, v5 to v7, with V2 or V3 node/attribute metadata.

Returns a list of root nodes; each node is ``{"name": str, "attrs": {...}, "children": [...]}``
with ``attrs`` and ``children`` omitted when empty (same shape as the legacy reader).
"""

from __future__ import annotations

import io
import os
import struct
import uuid
import zlib
from typing import Any, BinaryIO

from bg3chronicles.formats.compression import (
    LZ4_FRAME_MAGIC,
    lz4_block_decompress,
    lz4_frame_decompress,
    zstd_decompress,
)

Node = dict[str, Any]


def _section(f: BinaryIO, usize: int, csize: int, method: int) -> bytes:
    if usize == 0:
        return b""
    if csize == 0:
        return f.read(usize)
    data = f.read(csize)
    if method == 2:
        if data[:4] == LZ4_FRAME_MAGIC:
            return lz4_frame_decompress(data)
        return lz4_block_decompress(data, usize)
    if method == 3:
        return zstd_decompress(data, usize)
    if method == 1:
        return zlib.decompress(data)
    raise ValueError(method)


def _read_str(b: bytes) -> str:
    return b.split(b"\0")[0].decode("utf-8", "replace")


def larian_guid(b: bytes) -> str:
    """UUID in Larian byte order (the last 8 bytes are swapped in pairs)."""
    bb = bytearray(b)
    for k in range(8, 16, 2):
        bb[k], bb[k + 1] = bb[k + 1], bb[k]
    return str(uuid.UUID(bytes_le=bytes(bb)))


def parse_value(t: int, b: bytes) -> Any:
    if t == 1:
        return b[0]
    if t == 2:
        return struct.unpack("<h", b)[0]
    if t == 3:
        return struct.unpack("<H", b)[0]
    if t == 4:
        return struct.unpack("<i", b)[0]
    if t == 5:
        return struct.unpack("<I", b)[0]
    if t == 6:
        return round(struct.unpack("<f", b)[0], 4)
    if t == 7:
        return struct.unpack("<d", b)[0]
    if t in (8, 9, 10):
        return list(struct.unpack(f"<{len(b) // 4}i", b))
    if 11 <= t <= 18:
        return [round(x, 4) for x in struct.unpack(f"<{len(b) // 4}f", b)]
    if t == 19:
        return bool(b[0])
    if t in (20, 21, 22, 23, 29, 30):
        return _read_str(b)
    if t in (24, 32):
        return struct.unpack("<Q", b)[0]
    if t == 26:
        return struct.unpack("<q", b)[0]
    if t == 27:
        return struct.unpack("<b", b)[0]
    if t == 25:
        return b.hex()
    if t == 31:
        return larian_guid(b)
    if t in (28, 33):  # TranslatedString / TranslatedFSString: version + handle
        ver = struct.unpack_from("<H", b, 0)[0]
        n = struct.unpack_from("<i", b, 2)[0]
        return {"handle": _read_str(b[6 : 6 + n]), "version": ver}
    return b.hex()


def read_lsf(source: bytes | bytearray | str | os.PathLike[str]) -> list[Node]:
    """Parse an LSF file from bytes or a path."""
    if isinstance(source, (bytes, bytearray)):
        return _parse(io.BytesIO(source))
    with open(source, "rb") as f:
        return _parse(f)


def _parse(f: BinaryIO) -> list[Node]:
    magic, ver, _engine = struct.unpack("<4sIQ", f.read(16))
    if magic != b"LSOF" or ver < 5:
        raise ValueError(f"not an LSF v5+ file: {magic!r} v{ver}")
    if ver >= 6:
        su, sc, _ku, _kc, nu, nc, au, ac, vu, vc, cflags, _, _, fmt = struct.unpack(
            "<10IBBHI", f.read(48)
        )
    else:
        su, sc, nu, nc, au, ac, vu, vc, cflags, _, _, fmt = struct.unpack("<8IBBHI", f.read(40))
    method = cflags & 0x0F
    names_b = _section(f, su, sc, method)
    nodes_b = _section(f, nu, nc, method)
    attrs_b = _section(f, au, ac, method)
    vals_b = _section(f, vu, vc, method)

    names: list[list[str]] = []
    p = 0
    (nh,) = struct.unpack_from("<I", names_b, p)
    p += 4
    for _ in range(nh):
        (cnt,) = struct.unpack_from("<H", names_b, p)
        p += 2
        bucket = []
        for _ in range(cnt):
            (ln,) = struct.unpack_from("<H", names_b, p)
            p += 2
            bucket.append(names_b[p : p + ln].decode("utf-8"))
            p += ln
        names.append(bucket)

    def nm(h: int) -> str:
        return names[h >> 16][h & 0xFFFF]

    extended = fmt == 1
    nodes: list[Node] = []
    if extended:
        for k in range(0, len(nodes_b), 16):
            h, parent, _nxt, fa = struct.unpack_from("<IiiI", nodes_b, k)
            nodes.append({"name": nm(h), "parent": parent, "fa": fa})
    else:
        for k in range(0, len(nodes_b), 12):
            h, fa, parent = struct.unpack_from("<Iii", nodes_b, k)
            nodes.append({"name": nm(h), "parent": parent, "fa": fa})
    for n in nodes:
        n["attrs"] = {}
        n["children"] = []
    if extended:
        al = [struct.unpack_from("<IIiI", attrs_b, k) for k in range(0, len(attrs_b), 16)]
        for n in nodes:
            a = n["fa"]
            while 0 <= a < len(al):
                h, tl, nxt, off = al[a]
                t, ln = tl & 0x3F, tl >> 6
                n["attrs"][nm(h)] = parse_value(t, vals_b[off : off + ln])
                a = nxt
    else:
        off = 0
        for k in range(0, len(attrs_b), 12):
            h, tl, ni = struct.unpack_from("<IIi", attrs_b, k)
            t, ln = tl & 0x3F, tl >> 6
            nodes[ni]["attrs"][nm(h)] = parse_value(t, vals_b[off : off + ln])
            off += ln
    roots: list[Node] = []
    for n in nodes:
        (nodes[n["parent"]]["children"] if n["parent"] >= 0 else roots).append(n)
    for n in nodes:
        del n["parent"], n["fa"]
        if not n["children"]:
            del n["children"]
        if not n["attrs"]:
            del n["attrs"]
    return roots
