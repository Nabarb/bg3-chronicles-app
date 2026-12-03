"""Lookup cache per game version and language (M1-08)."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

import pytest

from bg3chronicles.gamepaths import GameInstall
from bg3chronicles.jobs import Cancelled, CancelToken
from bg3chronicles.lookup import cache
from bg3chronicles.save import load_lookup
from tests.synth.gamedata import write_game


@pytest.fixture(scope="module")
def game_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_game(tmp_path_factory.mktemp("game") / "BG3", languages=("English", "Italian"))


def install(root: Path, version: str | None = "4.1.1.100") -> GameInstall:
    return GameInstall(root, "manual", root / "bin" / "bg3.exe", version)


def test_default_root() -> None:
    assert cache.default_root({"LOCALAPPDATA": "C:/L"}) == Path("C:/L/BG3Chronicles/lookup")
    assert cache.default_root({}).parts[-2:] == ("BG3Chronicles", "lookup")


def test_languages(game_root: Path) -> None:
    assert cache.languages(install(game_root)) == ["English", "Italian"]


def test_build_status_and_tables(game_root: Path, tmp_path: Path) -> None:
    g = install(game_root)
    assert cache.status(tmp_path, "4.1.1.100", "English") == "missing"
    events: list[tuple[str, int, int]] = []
    folder = cache.build_cache(g, "English", tmp_path, progress=lambda *e: events.append(e))
    assert folder == tmp_path / "4.1.1.100" / "English"
    assert cache.status(tmp_path, "4.1.1.100", "English") == "ready"
    marker = json.loads((folder / cache.MARKER).read_text(encoding="utf-8"))
    assert marker["schema_version"] == 1 and marker["game_version"] == "4.1.1.100"
    assert load_lookup(folder)["quests"]["SYN_Village"]["title"] == "Salva il villaggio"
    assert events[-1] == ("misc", 5, 5)
    # after a game update the old cache is "outdated" for the same language only
    assert cache.status(tmp_path, "4.1.2.0", "English") == "outdated"
    assert cache.status(tmp_path, "4.1.2.0", "Italian") == "missing"
    assert [p.name for p in folder.parent.iterdir()] == ["English"]  # no temporary folder left


def test_cancel_keeps_previous_cache(game_root: Path, tmp_path: Path) -> None:
    g = install(game_root)
    folder = cache.build_cache(g, "Italian", tmp_path)
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    token = CancelToken()

    def progress(phase: str, done: int, total: int) -> None:
        if phase == "chars" and done == 1:
            token.cancel()

    with pytest.raises(Cancelled):
        cache.build_cache(g, "Italian", tmp_path, progress=progress, cancel=token)
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before
    assert [p.name for p in folder.parent.iterdir()] == ["Italian"]
    # a full rebuild replaces it (the marker changes, the tables stay the same)
    cache.build_cache(g, "Italian", tmp_path)
    after = {p.name: p.read_bytes() for p in folder.iterdir()}
    assert {k: v for k, v in after.items() if not k.startswith("_")} == {
        k: v for k, v in before.items() if not k.startswith("_")
    }


def test_failed_build_leaves_nothing(game_root: Path, tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        cache.build_cache(install(game_root), "Klingon", tmp_path)
    assert cache.status(tmp_path, "4.1.1.100", "Klingon") == "missing"
    assert list((tmp_path / "4.1.1.100").iterdir()) == []


def test_replace_restores_old_folder_on_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dst = tmp_path / "dst"
    dst.mkdir()
    (dst / "old.json").write_text("old")
    src = tmp_path / "src"
    src.mkdir()
    real = os.replace
    calls = {"n": 0}

    def flaky(a: object, b: object) -> None:
        calls["n"] += 1
        if calls["n"] == 2:  # moving the new folder in fails
            raise PermissionError("locked")
        real(a, b)  # type: ignore[arg-type]

    monkeypatch.setattr(cache.os, "replace", flaky)
    with pytest.raises(PermissionError):
        cache._replace_dir(src, dst)
    assert (dst / "old.json").read_text() == "old"


def test_build_job_and_unknown_version(game_root: Path, tmp_path: Path) -> None:
    job = cache.build_job(install(game_root, version=None), "English", tmp_path).start()
    assert job.wait(60) and job.state == "done"
    assert job.result == tmp_path / "unknown" / "English"


def test_clean_removes_leftovers(tmp_path: Path) -> None:
    v = tmp_path / "4.1.1.100"
    (v / ".building-English-1234").mkdir(parents=True)
    (v / ".old-English-5678").mkdir()
    (v / "English").mkdir()
    (tmp_path / "stray.txt").write_text("x")
    cache.clean(tmp_path)
    assert [p.name for p in v.iterdir()] == ["English"]
    cache.clean(tmp_path / "missing")


def test_job_cancel_from_another_thread(game_root: Path, tmp_path: Path) -> None:
    gate = threading.Event()
    job = cache.build_job(install(game_root), "English", tmp_path)
    job.subscribe(lambda j: gate.set() if j.progress and j.progress.phase == "quests" else None)
    job.start()
    gate.wait(30)
    job.cancel()
    assert job.wait(60)
    assert job.state in ("cancelled", "done")  # it may finish before the cancel lands
    if job.state == "cancelled":
        assert cache.status(tmp_path, "4.1.1.100", "English") == "missing"
