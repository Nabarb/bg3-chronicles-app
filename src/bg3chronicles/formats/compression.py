"""Decompression used by Larian formats, through the ``zstandard`` and ``lz4`` wheels (ADR-004).

Replaces the ctypes calls to the system ``libzstd``/``liblz4`` of the legacy parser.
"""

from __future__ import annotations

import struct
import zlib

import lz4.block
import zstandard

LZ4_FRAME_MAGIC = b"\x04\x22\x4d\x18"
_LZ4_WINDOW = 64 * 1024
_FRAME_MAX_BLOCK = {4: 64 << 10, 5: 256 << 10, 6: 1 << 20, 7: 4 << 20}


def zstd_decompress(data: bytes, usize: int) -> bytes:
    """Decompress a zstd frame whose decompressed size is at most ``usize``."""
    return zstandard.ZstdDecompressor().decompress(data, max_output_size=usize)


def lz4_block_decompress(data: bytes, usize: int, history: bytes = b"") -> bytes:
    """Decompress one raw LZ4 block (no frame), optionally with a preceding history window.

    ``usize`` is an upper bound: the actual decompressed length is returned.
    """
    if history:
        out = lz4.block.decompress(data, uncompressed_size=usize, dict=history[-_LZ4_WINDOW:])
    else:
        out = lz4.block.decompress(data, uncompressed_size=usize)
    return bytes(out)


def lz4_frame_decompress(src: bytes) -> bytes:
    """Decompress an LZ4 frame as Larian writes it (linked blocks, optional checksums)."""
    if src[:4] != LZ4_FRAME_MAGIC:
        raise ValueError("not an lz4 frame")
    flg, bd = src[4], src[5]
    max_block = _FRAME_MAX_BLOCK[(bd >> 4) & 7]
    i = 6
    if flg & 0x08:  # content size
        i += 8
    if flg & 0x01:  # dictionary id
        i += 4
    i += 1  # header checksum
    out = bytearray()
    while True:
        (bs,) = struct.unpack_from("<I", src, i)
        i += 4
        if bs == 0:
            break
        uncompressed = bs & 0x80000000
        bs &= 0x7FFFFFFF
        blk = bytes(src[i : i + bs])
        i += bs
        if flg & 0x10:  # block checksum
            i += 4
        if uncompressed:
            out += blk
        else:
            out += lz4_block_decompress(blk, max_block, bytes(out[-_LZ4_WINDOW:]))
    return bytes(out)


def lz4_decompress(data: bytes, usize: int) -> bytes:
    """LZ4 as used for method 2: a frame if it has the magic, otherwise one raw block."""
    if data[:4] == LZ4_FRAME_MAGIC:
        return lz4_frame_decompress(data)
    return lz4_block_decompress(data, usize)


def decompress(data: bytes, method: int, usize: int) -> bytes:
    """Decompress by Larian method id: 0 none, 1 zlib, 2 lz4, 3 zstd."""
    if method == 0:
        return data
    if method == 1:
        return zlib.decompress(data)
    if method == 2:
        return lz4_decompress(data, usize)
    if method == 3:
        return zstd_decompress(data, usize)
    raise ValueError(f"unsupported compression {method}")
