"""M1-05 acceptance: the port writes the same files as the legacy tool, byte for byte, apart
from ``schema_version`` (and the envelope of the two text files, see ADR-011).

Needs real data, so it is skipped unless these are set:
- ``BG3C_PRIVATE_FIXTURES``: folder with ``<snapshot>/HonourMode.lsv``;
- ``BG3C_PRIVATE_GAMEDATA`` (optional): folder with ``Localization/English.pak`` and ``lookup/``.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from bg3chronicles.save import extract_state, load_lookup, write_outputs
from tests.golden.compare import assert_port_matches_legacy_files
from tests.legacy_oracle import legacy_extract

pytestmark = pytest.mark.private


@pytest.fixture
def gamedata() -> tuple[Path | None, Path | None]:
    root = os.environ.get("BG3C_PRIVATE_GAMEDATA")
    if not root:
        return None, None
    loca = Path(root) / "Localization" / "English.pak"
    lookup = Path(root) / "lookup"
    return (loca if loca.exists() else None), (lookup if lookup.is_dir() else None)


@pytest.mark.parametrize("variant", ["plain", "full"])
def test_port_matches_legacy(
    private_fixtures: Path,
    gamedata: tuple[Path | None, Path | None],
    tmp_path: Path,
    variant: str,
) -> None:
    loca, lookup = gamedata if variant == "full" else (None, None)
    if variant == "full" and not (loca and lookup):
        pytest.skip("BG3C_PRIVATE_GAMEDATA not set")
    saves = sorted(private_fixtures.glob("*/*.lsv"))
    assert saves, "no .lsv under BG3C_PRIVATE_FIXTURES"
    for original in saves:
        # never work on the original save: copy first
        lsv = tmp_path / original.parent.name / original.name
        lsv.parent.mkdir(parents=True)
        shutil.copy2(original, lsv)
        old_dir, new_dir = lsv.parent / "legacy", lsv.parent / "port"
        legacy_extract(lsv, old_dir, loca, lookup)
        write_outputs(extract_state(lsv, loca, load_lookup(lookup)), new_dir)
        assert_port_matches_legacy_files(new_dir, old_dir)
