"""ADTS rewritten as MP4 (M2-06): boxes, sample tables and the streams it refuses."""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from bg3chronicles.audio import mp4
from tests.synth.craig import adts


def boxes(data: bytes, at: int = 0, end: int | None = None) -> dict[bytes, tuple[int, int]]:
    """The boxes at one level: type -> (start of body, end)."""
    out: dict[bytes, tuple[int, int]] = {}
    end = len(data) if end is None else end
    while at < end:
        size, kind = struct.unpack_from(">I4s", data, at)
        out[kind] = (at + 8, at + size)
        at += size
    return out


def child(data: bytes, parent: tuple[int, int], *path: bytes, skip: int = 0) -> tuple[int, int]:
    span = parent
    for kind in path:
        span = boxes(data, span[0] + skip, span[1])[kind]
        skip = 0
    return span


def test_rewrite(tmp_path: Path) -> None:
    src = tmp_path / "1-nabarb.aac"
    src.write_bytes(adts(3))  # 141 frames of 8 bytes of payload after a 7-byte header
    seconds = mp4.adts_to_mp4(src, tmp_path / "out" / "1-nabarb.m4a")
    data = (tmp_path / "out" / "1-nabarb.m4a").read_bytes()
    assert seconds == pytest.approx(141 * 1024 / 48000)
    top = boxes(data)
    assert list(top) == [b"ftyp", b"moov", b"mdat"]
    assert data[top[b"ftyp"][0] : top[b"ftyp"][0] + 4] == b"M4A "
    mdat = top[b"mdat"]
    assert mdat[1] - mdat[0] == 141 * 8
    stbl = child(data, top[b"moov"], b"trak", b"mdia", b"minf", b"stbl")
    stsz = child(data, stbl, b"stsz")
    _, size, count = struct.unpack_from(">III", data, stsz[0])
    assert (size, count) == (0, 141)
    assert set(struct.unpack_from(">141I", data, stsz[0] + 12)) == {8}
    stco = child(data, stbl, b"stco")
    n = struct.unpack_from(">I", data, stco[0] + 4)[0]
    offsets = struct.unpack_from(f">{n}I", data, stco[0] + 8)
    assert n == 3 and offsets[0] == mdat[0] and offsets[1] == mdat[0] + 64 * 8  # 64 per chunk
    stsc = child(data, stbl, b"stsc")
    assert struct.unpack_from(">IIIIIII", data, stsc[0] + 4) == (2, 1, 64, 1, 3, 13, 1)
    mdhd = child(data, top[b"moov"], b"trak", b"mdia", b"mdhd")
    assert struct.unpack_from(">II", data, mdhd[0] + 12) == (48000, 141 * 1024)
    stsd = child(data, stbl, b"stsd")
    esds = data.index(b"esds", stsd[0])
    assert data[esds:].find(bytes([0x05, 0x80, 0x80, 0x80, 0x02, 0x11, 0x90])) > 0  # LC, 48k, 2ch
    assert not list((tmp_path / "out").glob("*.tmp"))


def test_exact_chunks_and_crc(tmp_path: Path) -> None:
    head = bytearray(adts(1)[:7])
    head[1] = 0xF0  # protection present: a 2-byte CRC follows the header
    length = 17
    head[3] = 0x80 | (length >> 11)
    head[4] = (length >> 3) & 0xFF
    head[5] = ((length & 7) << 5) | 0x1F
    src = tmp_path / "crc.aac"
    src.write_bytes((bytes(head) + bytes(length - 7)) * 64)
    mp4.adts_to_mp4(src, tmp_path / "crc.m4a")
    data = (tmp_path / "crc.m4a").read_bytes()
    stbl = child(data, boxes(data)[b"moov"], b"trak", b"mdia", b"minf", b"stbl")
    stsc = child(data, stbl, b"stsc")
    assert struct.unpack_from(">IIII", data, stsc[0] + 4) == (1, 1, 64, 1)
    assert boxes(data)[b"mdat"][1] - boxes(data)[b"mdat"][0] == 64 * 8


@pytest.mark.parametrize(
    ("data", "why"),
    [
        (b"", "empty"),
        (b"RIFF" + bytes(20), "sync"),
        (
            adts(1)[:15] + bytes([0xFF, 0xF1, 0x40 | (4 << 2), 0x80, 0x01, 0xFF, 0xFC]) + bytes(8),
            "config",
        ),
        (adts(1)[:6] + bytes([0xFD]) + bytes(8), "blocks"),
        (adts(1)[:15][:-3], "frame"),
        (bytes([0xFF, 0xF1, 0x40 | (14 << 2), 0x80, 0x01, 0xFF, 0xFC]) + bytes(8), "frame"),
    ],
)
def test_refused(tmp_path: Path, data: bytes, why: str) -> None:
    src = tmp_path / "bad.aac"
    src.write_bytes(data)
    with pytest.raises(mp4.AdtsError, match=why):
        mp4.adts_to_mp4(src, tmp_path / "bad.m4a")
    assert not (tmp_path / "bad.m4a").exists()
