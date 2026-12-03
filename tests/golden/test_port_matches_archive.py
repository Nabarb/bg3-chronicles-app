"""M1-06 golden test on real saves: the port must reproduce the outputs archived next to each
save in ``BG3C_PRIVATE_FIXTURES`` (``<snapshot>/HonourMode.lsv`` with ``state.json``,
``state_text.json``, ``dialogs_text.json`` in the legacy format).

The archived files were produced with dialog texts and lookup tables, so this test also needs
``BG3C_PRIVATE_GAMEDATA`` (``Localization/English.pak`` and ``lookup/``). Skipped otherwise.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from bg3chronicles.save import extract_state, load_lookup, write_outputs
from tests.golden.compare import assert_port_matches_legacy_files

pytestmark = pytest.mark.private


def _snapshots(root: Path) -> list[Path]:
    return sorted(p.parent for p in root.glob("*/*.lsv") if (p.parent / "state.json").exists())


def test_port_matches_archived_outputs(private_fixtures: Path, tmp_path: Path) -> None:
    gamedata = os.environ.get("BG3C_PRIVATE_GAMEDATA")
    if not gamedata:
        pytest.skip("BG3C_PRIVATE_GAMEDATA not set")
    loca = Path(gamedata) / "Localization" / "English.pak"
    lookup = Path(gamedata) / "lookup"
    snapshots = _snapshots(private_fixtures)
    assert snapshots, "no snapshot with an archived state.json under BG3C_PRIVATE_FIXTURES"
    for snap in snapshots:
        original = next(snap.glob("*.lsv"))
        lsv = tmp_path / snap.name / original.name  # never work on the original save
        lsv.parent.mkdir(parents=True)
        shutil.copy2(original, lsv)
        out = tmp_path / snap.name / "port"
        write_outputs(extract_state(lsv, loca, load_lookup(lookup)), out)
        assert_port_matches_legacy_files(out, snap)
