"""Synthetic tests for the format readers: no game data involved."""

from __future__ import annotations

import dataclasses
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
from bg3chronicles.save import load_lookup
from tests.synth.writers import loca_bytes, lspk_bytes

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
    path.write_bytes(lspk_bytes(files))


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


def test_loca(tmp_path: Path) -> None:
    entries = {"h0001": "Grove", "h0002": "Città bassa"}
    raw = loca_bytes(entries)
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


def test_lz4_frame_header_variants() -> None:
    plain = lz4.frame.compress(PAYLOAD[:100000], store_size=False, block_linked=True)
    assert compression.lz4_frame_decompress(plain) == PAYLOAD[:100000]
    # dictionary id flag: 4 more header bytes (the reader skips the header checksum)
    patched = bytearray(plain)
    patched[4] |= 0x01
    patched[6:6] = b"\x00\x00\x00\x00"
    assert compression.lz4_frame_decompress(bytes(patched)) == PAYLOAD[:100000]


def test_lz4_frame_uncompressed_blocks() -> None:
    noise = os.urandom(200000)
    data = lz4.frame.compress(noise, block_size=lz4.frame.BLOCKSIZE_MAX64KB, block_linked=True)
    assert compression.lz4_frame_decompress(data) == noise


def test_loca_rejects_other_files() -> None:
    with pytest.raises(ValueError):
        loca.parse_loca(b"NOPE" + bytes(20))


def test_lspk_read_all_and_errors(tmp_path: Path) -> None:
    files = {"a.txt": (b"alpha", 0), "b.bin": (PAYLOAD[:999], 3)}
    p = tmp_path / "x.pak"
    _write_lspk(p, files)
    with lspk.Package(p) as pkg:
        assert pkg.read_all() == {k: v for k, (v, _) in files.items()}
        multipart = dataclasses.replace(pkg.entries[0], part=1)
        with pytest.raises(ValueError, match="multi-part"):
            pkg.read(multipart)
    raw = bytearray(p.read_bytes())
    raw[4:8] = struct.pack("<I", 16)
    p.write_bytes(bytes(raw))
    with pytest.raises(ValueError, match="version 16"):
        lspk.Package(p)


def test_load_lookup_skips_missing_tables(tmp_path: Path) -> None:
    (tmp_path / "quests.json").write_text('{"Q": {"title": "T"}}', encoding="utf-8")
    assert load_lookup(tmp_path) == {"quests": {"Q": {"title": "T"}}}
    assert load_lookup(None) == {}
