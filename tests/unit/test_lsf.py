"""Synthetic tests for the LSF reader: every header version, node layout, compression method
and value type, through files written by ``tests.synth.writers``."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles.formats.lsf import parse_value, read_lsf
from tests.synth.writers import N, encode_value, lsf_bytes

GUID = "7c237c1b-1234-5678-9abc-def012345678"

# name -> (type, written value, value expected from the reader)
VALUES: dict[str, tuple[int, Any, Any]] = {
    "u8": (1, 200, 200),
    "i16": (2, -1234, -1234),
    "u16": (3, 54321, 54321),
    "i32": (4, -70000, -70000),
    "u32": (5, 4_000_000_000, 4_000_000_000),
    "f32": (6, 1.23456, 1.2346),
    "f64": (7, 2.5e-10, 2.5e-10),
    "ivec2": (8, [1, -2], [1, -2]),
    "ivec3": (9, [1, 2, 3], [1, 2, 3]),
    "ivec4": (10, [1, 2, 3, 4], [1, 2, 3, 4]),
    "vec2": (11, [0.5, -1.25], [0.5, -1.25]),
    "vec3": (12, [0.1, 0.2, 0.3], [0.1, 0.2, 0.3]),
    "vec4": (13, [1.0, 2.0, 3.0, 4.0], [1.0, 2.0, 3.0, 4.0]),
    "mat2": (14, [1.0, 0.0, 0.0, 1.0], [1.0, 0.0, 0.0, 1.0]),
    "mat4": (18, [float(i) for i in range(16)], [float(i) for i in range(16)]),
    "bool": (19, True, True),
    "string": (20, "plain", "plain"),
    "path": (21, "Public/Synth/a.lsx", "Public/Synth/a.lsx"),
    "fixed": (22, "FixedString", "FixedString"),
    "lsstring": (23, "Città", "Città"),
    "u64": (24, 2**63 + 5, 2**63 + 5),
    "buffer": (25, b"\x00\xffAB", "00ff4142"),
    "i64": (26, -(2**40), -(2**40)),
    "i8": (27, -5, -5),
    "tstring": (28, ("h123abc", 3), {"handle": "h123abc", "version": 3}),
    "wstring": (29, "wide", "wide"),
    "lswstring": (30, "lswide", "lswide"),
    "guid": (31, GUID, GUID),
    "u64b": (32, 7, 7),
    "tfsstring": (33, ("h999", 1), {"handle": "h999", "version": 1}),
    "unknown": (40, b"\x01\x02", "0102"),
}


def _tree() -> tuple[list[N], list[dict[str, Any]]]:
    """Two roots, nested children, a node without attributes and leaves without children."""
    half = len(VALUES) // 2
    items = list(VALUES.items())
    a = {k: (t, v) for k, (t, v, _) in items[:half]}
    b = {k: (t, v) for k, (t, v, _) in items[half:]}
    ea = {k: e for k, (_, _, e) in items[:half]}
    eb = {k: e for k, (_, _, e) in items[half:]}
    roots = [
        N("Root", {"Id": (4, 1)}, [
            N("Group", children=[N("LeafA", a), N("LeafB", b)]),
            N("Empty"),
        ]),
        N("Second", {"Name": (22, "two")}),
    ]  # fmt: skip
    expected = [
        {
            "name": "Root",
            "attrs": {"Id": 1},
            "children": [
                {
                    "name": "Group",
                    "children": [
                        {"name": "LeafA", "attrs": ea},
                        {"name": "LeafB", "attrs": eb},
                    ],
                },
                {"name": "Empty"},
            ],
        },
        {"name": "Second", "attrs": {"Name": "two"}},
    ]
    return roots, expected


COMPRESSION = [
    pytest.param(0, False, False, id="stored"),
    pytest.param(1, False, False, id="zlib"),
    pytest.param(2, False, False, id="lz4-block"),
    pytest.param(2, True, False, id="lz4-frame"),
    pytest.param(3, False, False, id="zstd"),
    pytest.param(3, False, True, id="zstd-flag-but-stored"),
]


@pytest.mark.parametrize("version", [5, 6, 7])
@pytest.mark.parametrize("extended", [False, True], ids=["v2-layout", "v3-layout"])
@pytest.mark.parametrize(("method", "frame", "store"), COMPRESSION)
def test_roundtrip(version: int, extended: bool, method: int, frame: bool, store: bool) -> None:
    roots, expected = _tree()
    raw = lsf_bytes(roots, version, extended, method, frame, store)
    assert read_lsf(raw) == expected


def test_read_from_path_and_bytearray(tmp_path: Path) -> None:
    roots, expected = _tree()
    p = tmp_path / "x.lsf"
    p.write_bytes(lsf_bytes(roots))
    assert read_lsf(p) == expected
    assert read_lsf(str(p)) == expected
    assert read_lsf(bytearray(p.read_bytes())) == expected


def test_nodes_without_attributes_have_empty_value_section() -> None:
    roots = [N("A", children=[N("B"), N("C", children=[N("D")])])]
    expected = [
        {"name": "A", "children": [{"name": "B"}, {"name": "C", "children": [{"name": "D"}]}]}
    ]
    for extended in (False, True):
        assert read_lsf(lsf_bytes(roots, extended=extended, method=3)) == expected


def test_many_siblings_keep_order() -> None:
    kids = [N("Item", {"Index": (4, i)}) for i in range(300)]
    tree = read_lsf(lsf_bytes([N("List", children=kids)], method=2, buckets=7))
    assert [c["attrs"]["Index"] for c in tree[0]["children"]] == list(range(300))


def test_rejects_other_files() -> None:
    with pytest.raises(ValueError, match="not an LSF"):
        read_lsf(b"NOPE" + bytes(60))
    old = bytearray(lsf_bytes([N("A")], version=5))
    old[4:8] = struct.pack("<I", 4)
    with pytest.raises(ValueError, match="v4"):
        read_lsf(bytes(old))


def test_rejects_unknown_compression() -> None:
    raw = bytearray(lsf_bytes([N("A", {"X": (4, 1)})], version=6, method=3))
    raw[16 + 40] = 7  # compression flags byte of the v6+ header
    with pytest.raises(ValueError):
        read_lsf(bytes(raw))


@pytest.mark.parametrize("name", list(VALUES))
def test_parse_value_inverts_encode(name: str) -> None:
    t, v, expected = VALUES[name]
    assert parse_value(t, encode_value(t, v)) == expected
