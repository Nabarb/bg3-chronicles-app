"""Synthetic tests for the format readers: no game data involved."""

from __future__ import annotations

import os
import struct
import uuid
import zlib
from pathlib import Path

import lz4.block
import lz4.frame
import pytest
import zstandard

from bg3chronicles.formats import compression, loca, lspk
from bg3chronicles.formats.lsf import larian_guid, parse_value

PAYLOAD = b"".join(f"line {i}: the party rests at camp\n".encode() for i in range(20000))


def test_zstd() -> None:
    data = zstandard.ZstdCompressor().compress(PAYLOAD)
    assert compression.decompress(data, 3, len(PAYLOAD)) == PAYLOAD


def test_zlib_and_stored() -> None:
    assert compression.decompress(zlib.compress(PAYLOAD), 1, len(PAYLOAD)) == PAYLOAD
    assert compression.decompress(PAYLOAD, 0, len(PAYLOAD)) == PAYLOAD
    with pytest.raises(ValueError):
        compression.decompress(PAYLOAD, 9, 0)


def test_lz4_block() -> None:
    data = lz4.block.compress(PAYLOAD, store_size=False)
    assert compression.decompress(data, 2, len(PAYLOAD)) == PAYLOAD


@pytest.mark.parametrize("block_checksum", [False, True])
def test_lz4_frame_linked_blocks(block_checksum: bool) -> None:
    data = lz4.frame.compress(
        PAYLOAD,
        block_size=lz4.frame.BLOCKSIZE_MAX64KB,
        block_linked=True,
        block_checksum=block_checksum,
        content_checksum=True,
    )
    assert len(PAYLOAD) > 4 * 65536  # several linked blocks
    assert compression.decompress(data, 2, 0) == PAYLOAD


def test_lz4_frame_rejects_other_data() -> None:
    with pytest.raises(ValueError):
        compression.lz4_frame_decompress(b"nope" + bytes(10))


def _write_lspk(path: Path, files: dict[str, tuple[bytes, int]]) -> None:
    """Minimal LSPK v18 writer: name -> (data, method)."""
    body = bytearray()
    table = bytearray()
    offset = 40
    for name, (data, method) in files.items():
        packed = {
            0: lambda d: d,
            1: zlib.compress,
            2: lambda d: lz4.block.compress(d, store_size=False),
            3: lambda d: zstandard.ZstdCompressor().compress(d),
        }[method](data)
        entry = name.encode().ljust(256, b"\0")
        entry += struct.pack("<IHBBII", offset & 0xFFFFFFFF, offset >> 32, 0, method, len(packed),
                             len(data) if method else 0)  # fmt: skip
        table += entry
        body += packed
        offset += len(packed)
    ctable = lz4.block.compress(bytes(table), store_size=False)
    header = b"LSPK" + struct.pack("<IQI", 18, offset, 0) + bytes(20)
    path.write_bytes(header + body + struct.pack("<II", len(files), len(ctable)) + ctable)


def test_lspk_roundtrip(tmp_path: Path) -> None:
    files = {
        "SaveInfo.json": (b'{"Current Level": "WLD_Main_A"}', 0),
        "Globals.lsf": (PAYLOAD[:5000], 3),
        "meta.lsf": (PAYLOAD[:3000], 2),
        "Story/StorySave.bin": (PAYLOAD[:2000], 1),
    }
    pkg_path = tmp_path / "test.lsv"
    _write_lspk(pkg_path, files)
    with lspk.Package(pkg_path) as pkg:
        assert [e.name for e in pkg.entries] == list(files)
        for name, (data, _) in files.items():
            assert pkg.read(name) == data
        with pytest.raises(KeyError):
            pkg.find("missing")
    written = lspk.extract(pkg_path, tmp_path / "out")
    assert (tmp_path / "out" / "Story" / "StorySave.bin").read_bytes() == PAYLOAD[:2000]
    assert len(written) == len(files)


def test_lspk_rejects_other_files(tmp_path: Path) -> None:
    p = tmp_path / "x.pak"
    p.write_bytes(b"NOPE" + bytes(60))
    with pytest.raises(ValueError):
        lspk.Package(p)


def _loca_bytes(entries: dict[str, str]) -> bytes:
    texts = [t.encode() + b"\0" for t in entries.values()]
    header = bytearray()
    for (key, _), text in zip(entries.items(), texts, strict=True):
        header += key.encode().ljust(64, b"\0") + struct.pack("<HI", 1, len(text))
    toff = 12 + len(header)
    return b"LOCA" + struct.pack("<II", len(entries), toff) + bytes(header) + b"".join(texts)


def test_loca(tmp_path: Path) -> None:
    entries = {"h0001": "Grove", "h0002": "Città bassa"}
    raw = _loca_bytes(entries)
    assert loca.parse_loca(raw) == entries
    p = tmp_path / "English.loca"
    p.write_bytes(raw)
    assert loca.load(p) == entries
    pak = tmp_path / "English.pak"
    _write_lspk(pak, {"Localization/English/english.loca": (raw, 3), "x.txt": (b"x", 0)})
    assert loca.load(os.fspath(pak)) == entries


def test_larian_guid_swaps_last_pairs() -> None:
    g = uuid.UUID("7c237c1b-1234-5678-9abc-def012345678")
    raw = bytearray(g.bytes_le)
    for k in range(8, 16, 2):
        raw[k], raw[k + 1] = raw[k + 1], raw[k]
    assert larian_guid(bytes(raw)) == str(g)
    assert parse_value(31, bytes(raw)) == str(g)


@pytest.mark.parametrize(
    ("t", "raw", "expected"),
    [
        (1, b"\x07", 7),
        (4, struct.pack("<i", -3), -3),
        (6, struct.pack("<f", 1.23456), 1.2346),
        (19, b"\x01", True),
        (22, b"Nab\0junk", "Nab"),
        (28, struct.pack("<Hi", 2, 4) + b"h12\0", {"handle": "h12", "version": 2}),
        (99, b"\xab", "ab"),
    ],
)
def test_parse_value(t: int, raw: bytes, expected: object) -> None:
    assert parse_value(t, raw) == expected
