"""The lookup builder on a synthetic game install (``tests/synth/gamedata.py``), in CI:
the port must write the same tables as the legacy ``build_lookup.py``."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path

import pytest

from bg3chronicles.jobs import Cancelled, CancelToken
from bg3chronicles.lookup import ALL_PHASES, build_lookup
from tests.legacy_oracle import load_legacy
from tests.synth.gamedata import write_game


@pytest.fixture(scope="module")
def game(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_game(tmp_path_factory.mktemp("game") / "Baldurs Gate 3")


def _legacy(data: Path, out: Path, phases: tuple[str, ...] | list[str]) -> None:
    english = data / "Localization" / "English.pak"
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        load_legacy()["build_lookup"].main(str(data), str(english), str(out), ",".join(phases))


def _assert_same_tables(port: Path, legacy: Path) -> None:
    names = sorted(p.name for p in legacy.iterdir())
    assert names == sorted(p.name for p in port.iterdir())
    for name in names:
        if name != "_meta.json":
            assert (port / name).read_bytes() == (legacy / name).read_bytes(), name


def test_all_phases_match_legacy(game: Path, tmp_path: Path) -> None:
    data = game / "Data"
    build_lookup(data, data / "Localization" / "English.pak", tmp_path / "port")
    _legacy(data, tmp_path / "legacy", ALL_PHASES)
    _assert_same_tables(tmp_path / "port", tmp_path / "legacy")
    meta = json.loads((tmp_path / "port" / "_meta.json").read_text(encoding="utf-8"))
    assert meta["schema_version"] == 1 and set(meta["sources"]) == {"Gustav.pak", "Shared.pak"}
    assert len(list((tmp_path / "port").iterdir())) == 14


def test_partial_rebuild_reuses_templates(game: Path, tmp_path: Path) -> None:
    """Rebuilding only 'stats' reads names from the templates.json already in the folder."""
    data = game / "Data"
    eng = data / "Localization" / "English.pak"
    for out, run in ((tmp_path / "port", None), (tmp_path / "legacy", _legacy)):
        if run is None:
            build_lookup(data, eng, out)
            build_lookup(data, eng, out, ["stats"])
        else:
            run(data, out, ALL_PHASES)
            run(data, out, ["stats"])
    _assert_same_tables(tmp_path / "port", tmp_path / "legacy")


def test_progress_reports_every_phase(game: Path, tmp_path: Path) -> None:
    data = game / "Data"
    events: list[tuple[str, int, int]] = []
    build_lookup(data, data / "Localization" / "English.pak", tmp_path,
                 progress=lambda *e: events.append(e))  # fmt: skip
    phases = list(dict.fromkeys(p for p, _, _ in events))
    assert phases == ["loca", "open", *ALL_PHASES]
    for phase in phases:
        last = [e for e in events if e[0] == phase][-1]
        assert last[1] == last[2], last  # every phase reaches its total


@pytest.mark.parametrize("stop_at", ["loca", "open", "flags", "misc"])
def test_cancel_stops_between_files(game: Path, tmp_path: Path, stop_at: str) -> None:
    data = game / "Data"
    token = CancelToken()

    def progress(phase: str, done: int, total: int) -> None:
        if phase == stop_at and done == 1:
            token.cancel()

    with pytest.raises(Cancelled):
        build_lookup(data, data / "Localization" / "English.pak", tmp_path,
                     progress=progress, cancel=token)  # fmt: skip
    assert not (tmp_path / "_meta.json").exists()
