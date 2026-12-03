"""M1-05 acceptance: the port writes the same files as the legacy tool, byte for byte, apart
from ``schema_version`` (and the envelope of the two text files, see ADR-011).

Needs real data, so it is skipped unless these are set:
- ``BG3C_PRIVATE_FIXTURES``: folder with ``<snapshot>/HonourMode.lsv``;
- ``BG3C_PRIVATE_GAMEDATA`` (optional): folder with ``Localization/English.pak`` and ``lookup/``.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles.save import extract_state, load_lookup, write_outputs
from tests.legacy_oracle import legacy_extract

pytestmark = pytest.mark.private


def _legacy_bytes(obj: Any) -> bytes:
    return json.dumps(obj, indent=1, ensure_ascii=False).encode("utf-8")


def _saves(root: Path) -> list[Path]:
    return sorted(root.glob("*/*.lsv"))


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
    saves = _saves(private_fixtures)
    assert saves, "no .lsv under BG3C_PRIVATE_FIXTURES"
    for original in saves:
        # never work on the original save: copy first
        lsv = tmp_path / original.parent.name / original.name
        lsv.parent.mkdir(parents=True)
        shutil.copy2(original, lsv)

        old_dir, new_dir = tmp_path / "legacy", tmp_path / "port"
        legacy_extract(lsv, old_dir, loca, lookup)
        ex = extract_state(lsv, loca, load_lookup(lookup))
        write_outputs(ex, new_dir)

        new_state = json.loads((new_dir / "state.json").read_text(encoding="utf-8"))
        assert new_state.pop("schema_version") == 1
        assert _legacy_bytes(new_state) == (old_dir / "state.json").read_bytes()
        for name, key in (("state_text.json", "quests"), ("dialogs_text.json", "dialogs")):
            old = old_dir / name
            new = new_dir / name
            assert old.exists() == new.exists(), name
            if old.exists():
                env = json.loads(new.read_text(encoding="utf-8"))
                assert env["schema_version"] == 1
                assert _legacy_bytes(env[key]) == old.read_bytes(), name
        shutil.rmtree(old_dir)
        shutil.rmtree(new_dir)
