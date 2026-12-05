"""M1-28 on real data: the character portraits of the saves in ``BG3C_PRIVATE_FIXTURES``.

Every portrait is a WebP image tied to a named character with a template; the save after
Session 03 has those of the three player characters and of the recruited companions.
"""

from __future__ import annotations

import shutil
import struct
from pathlib import Path

import pytest

from bg3chronicles.save import extract_state

pytestmark = pytest.mark.private


def _webp_size(data: bytes) -> tuple[int, int] | None:
    """Width and height of a lossy (VP8) WebP, None for other kinds."""
    if data[12:16] != b"VP8 ":
        return None
    w, h = struct.unpack_from("<HH", data, 26)
    return w & 0x3FFF, h & 0x3FFF


def test_portraits_of_real_saves(private_fixtures: Path, tmp_path: Path) -> None:
    saves = sorted(private_fixtures.glob("*/*.lsv"))
    assert saves, "no .lsv under BG3C_PRIVATE_FIXTURES"
    for original in saves:
        lsv = tmp_path / original.parent.name / original.name  # copy first
        lsv.parent.mkdir(parents=True)
        shutil.copy2(original, lsv)
        portraits = extract_state(lsv).portraits
        assert portraits, original
        templates = [who["template"] for who, _ in portraits]
        assert len(set(templates)) == len(templates)
        for who, data in portraits:
            assert who["name"] and data[:4] == b"RIFF" and data[8:12] == b"WEBP", who
            assert _webp_size(data) in (None, (300, 300)), who
        if "Sessione 03" in original.parent.name:
            names = {who["name"] for who, _ in portraits}
            assert {"Shadowheart", "Lae'zel", "Karlach"} <= names
            assert len(names) >= 6  # three player characters and the companions
