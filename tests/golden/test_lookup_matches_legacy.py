"""M1-05 acceptance for the lookup tables: the port writes the same tables as the legacy
``build_lookup.py`` from the same game files (``_meta.json`` aside: build time, schema_version).

Reads the game install, so it is skipped unless ``BG3C_GAME_DATA`` names the game ``Data`` folder
(with ``Gustav.pak``, ``Shared.pak`` and ``Localization/English.pak``). Phases default to the quick
ones; set ``BG3C_LOOKUP_PHASES=all`` for the full build (several minutes per side).
"""

from __future__ import annotations

import contextlib
import io
import os
from pathlib import Path

import pytest

from bg3chronicles.lookup import ALL_PHASES, build_lookup
from tests.legacy_oracle import load_legacy

pytestmark = pytest.mark.private


def test_lookup_matches_legacy(tmp_path: Path) -> None:
    data = os.environ.get("BG3C_GAME_DATA")
    if not data or not (Path(data) / "Gustav.pak").exists():
        pytest.skip("BG3C_GAME_DATA not set")
    phases_env = os.environ.get("BG3C_LOOKUP_PHASES", "quests,misc")
    phases = list(ALL_PHASES) if phases_env == "all" else phases_env.split(",")
    english = Path(data) / "Localization" / "English.pak"

    old, new = tmp_path / "legacy", tmp_path / "port"
    with contextlib.redirect_stdout(io.StringIO()):
        load_legacy()["build_lookup"].main(data, str(english), str(old), ",".join(phases))
    build_lookup(data, english, new, phases)

    old_files = sorted(p.name for p in old.iterdir())
    assert old_files == sorted(p.name for p in new.iterdir())
    for name in old_files:
        if name != "_meta.json":
            assert (old / name).read_bytes() == (new / name).read_bytes(), name
