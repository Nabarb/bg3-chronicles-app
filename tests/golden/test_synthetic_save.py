"""Golden tests on the synthetic save (``tests/synth/save.py``): they run in CI.

- the port's output must equal the committed golden files in ``tests/fixtures/golden``;
- the untouched legacy tool, run as an oracle, must produce the same files.

To regenerate the golden files after an intended change, run with ``BG3C_UPDATE_GOLDEN=1`` and
explain in the commit message why the output changed.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from bg3chronicles.save import extract_state, load_lookup, read_characters, write_outputs
from tests.golden.compare import assert_port_matches_legacy_files
from tests.legacy_oracle import legacy_extract
from tests.synth.save import HANDLES, WEBP_MERC, WEBP_TAV, build_save, write_gamedata

GOLDEN = Path(__file__).resolve().parents[1] / "fixtures" / "golden"
VARIANTS = ("plain", "full")


@pytest.fixture(scope="module")
def synth(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    root = tmp_path_factory.mktemp("synth")
    lsv = build_save(root / "Synthetic.lsv")
    loca, lookup = write_gamedata(root / "gamedata")
    return {"root": root, "lsv": lsv, "loca": loca, "lookup": lookup}


def _inputs(synth: dict[str, Path], variant: str) -> tuple[Path | None, Path | None]:
    return (synth["loca"], synth["lookup"]) if variant == "full" else (None, None)


@pytest.mark.parametrize("variant", VARIANTS)
def test_port_matches_golden(synth: dict[str, Path], tmp_path: Path, variant: str) -> None:
    loca, lookup = _inputs(synth, variant)
    ex = extract_state(synth["lsv"], loca, load_lookup(lookup))
    written = write_outputs(ex, tmp_path)
    golden = GOLDEN / f"synthetic-{variant}"
    if os.environ.get("BG3C_UPDATE_GOLDEN") == "1":
        shutil.rmtree(golden, ignore_errors=True)
        golden.mkdir(parents=True)
        for p in written.values():
            shutil.copy2(p, golden / p.name)
    expected = sorted(p.name for p in golden.glob("*.json"))
    assert sorted(p.name for p in written.values()) == expected
    for p in written.values():
        assert p.read_bytes() == (golden / p.name).read_bytes(), p.name


@pytest.mark.parametrize("variant", VARIANTS)
def test_port_matches_legacy_on_synthetic(
    synth: dict[str, Path], tmp_path: Path, variant: str
) -> None:
    loca, lookup = _inputs(synth, variant)
    lsv = tmp_path / "Synthetic.lsv"
    shutil.copy2(synth["lsv"], lsv)
    legacy_extract(lsv, tmp_path / "legacy", loca, lookup)
    write_outputs(extract_state(lsv, loca, load_lookup(lookup)), tmp_path / "port")
    assert_port_matches_legacy_files(tmp_path / "port", tmp_path / "legacy")


def test_handles_as_dict_equal_loca_file(synth: dict[str, Path]) -> None:
    from_file = extract_state(synth["lsv"], synth["loca"])
    from_dict = extract_state(synth["lsv"], dict(HANDLES))
    assert from_dict == from_file
    assert from_file.dialogs_text and from_file.state_text is None


def test_save_is_not_modified(synth: dict[str, Path]) -> None:
    before = synth["lsv"].read_bytes()
    extract_state(synth["lsv"], synth["loca"], load_lookup(synth["lookup"]))
    assert synth["lsv"].read_bytes() == before


def test_broken_ecs_block_is_reported(tmp_path: Path) -> None:
    lsv = build_save(tmp_path / "Broken.lsv", newage=b"JUNK" + bytes(60))
    st = extract_state(lsv).state
    assert st["ecs"] == {"error": "ValueError(\"not an LSMF block: b'JUNK'\")"}
    assert st["party"]  # the rest of the state is still there
    assert set(write_outputs(extract_state(lsv), tmp_path / "out")) == {"state"}


def test_read_characters_equals_extraction(synth: dict[str, Path]) -> None:
    lookup = load_lookup(synth["lookup"])
    ex = extract_state(synth["lsv"], None, lookup)
    assert read_characters(synth["lsv"], lookup) == ex.characters


def test_outputs_without_text(tmp_path: Path, synth: dict[str, Path]) -> None:
    written = write_outputs(extract_state(synth["lsv"]), tmp_path)
    # the roster and the portraits need no game text
    assert set(written) == {"state", "characters", "portraits"}
    raw = written["state"].read_bytes()
    assert not raw.endswith(b"\n")
    assert json.loads(raw)["schema_version"] == 1
    index = json.loads(written["portraits"].read_text(encoding="utf-8"))
    assert [p["name"] for p in index["portraits"]] == ["Mercenaria", "Tav il Grigio"]
    images = {p["name"]: (tmp_path / p["file"]).read_bytes() for p in index["portraits"]}
    assert images == {"Mercenaria": WEBP_MERC, "Tav il Grigio": WEBP_TAV}
    assert sorted(f.name for f in (tmp_path / "portraits").iterdir()) == [
        "22222222-0000-4000-8000-000000000001.webp",
        "22222222-0000-4000-8000-000000000006.webp",
    ]


def test_portraits_are_optional(tmp_path: Path) -> None:
    """A save whose ECS block has no portrait component (or no readable images) writes none."""
    from tests.synth.writers import LsmfBuilder

    b = LsmfBuilder()
    b.component("core.v0.EntityId", [], 16)
    b.component("core.v0.Level", [bytes(32)], 32)
    lsv = build_save(tmp_path / "NoPortraits.lsv", newage=b.build())
    ex = extract_state(lsv)
    assert ex.portraits is None
    assert "portraits" not in write_outputs(ex, tmp_path / "out")
    assert not (tmp_path / "out" / "portraits").exists()
