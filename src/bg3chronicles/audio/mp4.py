"""ADTS AAC (Craig's ``.aac`` tracks) rewritten as an MP4 audio file (M2-06), in pure Python.

A raw ADTS stream has no index: a browser seeks in it by guessing the bitrate, and Craig's tracks,
mostly silence, have a bitrate far from even, so a seek can land minutes away from the time asked
(Chromium reads a 2 h 45 min track as 4 h 42 min). The same frames in an MP4 container come with
their sizes and offsets, so seeking is exact. Nothing is re-encoded: each ADTS frame loses its
header and becomes one MP4 sample.
"""

from __future__ import annotations

import os
import struct
from pathlib import Path

_RATES = (96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350)
CHUNK = 64  # samples per chunk: about 1.4 s at 48 kHz


class AdtsError(ValueError):
    """The file is not an ADTS stream this module can rewrite."""


def _box(kind: bytes, *parts: bytes) -> bytes:
    body = b"".join(parts)
    return struct.pack(">I", 8 + len(body)) + kind + body


def _full(kind: bytes, version: int, flags: int, *parts: bytes) -> bytes:
    return _box(kind, struct.pack(">I", (version << 24) | flags), *parts)


def _descriptor(tag: int, body: bytes) -> bytes:
    n = len(body)  # size in four 7-bit groups, as most muxers write it
    size = bytes([0x80 | (n >> s) & 0x7F for s in (21, 14, 7)] + [n & 0x7F])
    return bytes([tag]) + size + body


def frames(data: bytes) -> tuple[list[tuple[int, int]], int, int, int]:
    """The frames of an ADTS stream as (offset, size) of their payload, and the stream's audio
    object type, sampling frequency index and channel configuration."""
    out: list[tuple[int, int]] = []
    at, n = 0, len(data)
    config: tuple[int, int, int] | None = None
    while at + 7 <= n:
        if data[at] != 0xFF or data[at + 1] & 0xF0 != 0xF0:
            raise AdtsError("sync")
        head = 7 if data[at + 1] & 0x01 else 9  # protection absent: no CRC
        aot = (data[at + 2] >> 6) + 1
        index = (data[at + 2] >> 2) & 0x0F
        channels = ((data[at + 2] & 0x01) << 2) | (data[at + 3] >> 6)
        length = ((data[at + 3] & 0x03) << 11) | (data[at + 4] << 3) | (data[at + 5] >> 5)
        if (data[at + 6] & 0x03) != 0:
            raise AdtsError("blocks")  # several raw blocks in one frame: not written by Craig
        if index >= len(_RATES) or length <= head or at + length > n:
            raise AdtsError("frame")
        if config is None:
            config = (aot, index, channels)
        elif config != (aot, index, channels):
            raise AdtsError("config")
        out.append((at + head, length - head))
        at += length
    if config is None:
        raise AdtsError("empty")
    return out, *config


def _moov(sizes: list[int], rate: int, aot: int, index: int, channels: int,
          chunk_offsets: list[int]) -> bytes:  # fmt: skip
    count = len(sizes)
    duration = count * 1024
    matrix = struct.pack(">9I", 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)
    mvhd = _full(b"mvhd", 0, 0, struct.pack(">IIIIIH10x", 0, 0, rate, duration, 0x10000, 0x100),
                 matrix, b"\0" * 24, struct.pack(">I", 2))  # fmt: skip
    tkhd = _full(b"tkhd", 0, 7, struct.pack(">IIIII8xHHH2x", 0, 0, 1, 0, duration, 0, 0, 0x100),
                 matrix, struct.pack(">II", 0, 0))  # fmt: skip
    mdhd = _full(b"mdhd", 0, 0, struct.pack(">IIIIHH", 0, 0, rate, duration, 0x55C4, 0))
    hdlr = _full(b"hdlr", 0, 0, struct.pack(">I4s12x", 0, b"soun"), b"SoundHandler\0")
    asc = struct.pack(">H", (aot << 11) | (index << 7) | (channels << 3))
    largest = max(sizes)
    bitrate = round(sum(sizes) * 8 * rate / duration)
    config = _descriptor(0x04, struct.pack(">BBBHII", 0x40, 0x15, largest >> 16 & 0xFF,
                                           largest & 0xFFFF, bitrate, bitrate)
                         + _descriptor(0x05, asc))  # fmt: skip
    esds = _full(b"esds", 0, 0, _descriptor(0x03, struct.pack(">HB", 1, 0) + config
                                            + _descriptor(0x06, b"\x02")))  # fmt: skip
    fixed_rate = rate << 16 if rate < 65536 else 0  # 16.16; 0 above 65535 Hz, as muxers do
    entry = struct.pack(">H8xHH4xI", 1, max(1, channels), 16, fixed_rate)
    mp4a = _box(b"mp4a", b"\0" * 6, entry, esds)
    stsd = _full(b"stsd", 0, 0, struct.pack(">I", 1), mp4a)
    stts = _full(b"stts", 0, 0, struct.pack(">III", 1, count, 1024))
    full, last = divmod(count, CHUNK)
    runs = [(1, CHUNK)] if full else []
    if last:
        runs.append((full + 1, last))
    stsc = _full(b"stsc", 0, 0, struct.pack(">I", len(runs)),
                 *(struct.pack(">III", first, n, 1) for first, n in runs))  # fmt: skip
    stsz = _full(b"stsz", 0, 0, struct.pack(">II", 0, count), struct.pack(f">{count}I", *sizes))
    if chunk_offsets and chunk_offsets[-1] > 0xFFFFFFFF:
        stco = _full(b"co64", 0, 0, struct.pack(">I", len(chunk_offsets)),
                     struct.pack(f">{len(chunk_offsets)}Q", *chunk_offsets))  # fmt: skip
    else:
        stco = _full(b"stco", 0, 0, struct.pack(">I", len(chunk_offsets)),
                     struct.pack(f">{len(chunk_offsets)}I", *chunk_offsets))  # fmt: skip
    stbl = _box(b"stbl", stsd, stts, stsc, stsz, stco)
    dinf = _box(b"dinf", _full(b"dref", 0, 0, struct.pack(">I", 1), _full(b"url ", 0, 1)))
    minf = _box(b"minf", _full(b"smhd", 0, 0, struct.pack(">HH", 0, 0)), dinf, stbl)
    trak = _box(b"trak", tkhd, _box(b"mdia", mdhd, hdlr, minf))
    return _box(b"moov", mvhd, trak)


def adts_to_mp4(source: Path, target: Path) -> float:
    """Write ``source`` (ADTS) as an MP4 file at ``target``, through a temporary file; returns
    the duration in seconds. :class:`AdtsError` when ``source`` cannot be rewritten."""
    data = source.read_bytes()
    found, aot, index, channels = frames(data)
    rate = _RATES[index]
    sizes = [size for _, size in found]
    ftyp = _box(b"ftyp", b"M4A ", struct.pack(">I", 0), b"M4A mp42isom")
    starts = [sum(sizes[i : i + CHUNK]) for i in range(0, len(sizes), CHUNK)]
    relative, total = [], 0
    for n in starts:
        relative.append(total)
        total += n
    # moov's size does not depend on the offsets' values, only on their count and width
    wide = len(ftyp) + 8 + total + 8 * len(relative) + 1_000_000 > 0xFFFFFFFF
    probe = [0xFFFFFFFF + 1 if wide else 0] * len(relative)
    head = len(ftyp) + len(_moov(sizes, rate, aot, index, channels, probe)) + 8
    moov = _moov(sizes, rate, aot, index, channels, [head + r for r in relative])
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    with tmp.open("wb") as f:
        f.write(ftyp)
        f.write(moov)
        f.write(struct.pack(">I", 8 + total) + b"mdat")
        view = memoryview(data)
        for offset, size in found:
            f.write(view[offset : offset + size])
    os.replace(tmp, target)
    return len(sizes) * 1024 / rate
