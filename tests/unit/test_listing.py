"""Save listing (M1-09) on synthetic saves."""

from __future__ import annotations

import datetime
import json
import os
import time
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles.gamepaths import savegames_dir
from bg3chronicles.save import list_saves, read_summary, read_thumbnail
from tests.synth.writers import N, lsf_bytes, lspk_bytes

WEBP = b"RIFF\x10\x00\x00\x00WEBPVP8 fake"


def meta(**attrs: tuple[int, Any]) -> bytes:
    m = N("MetaData", dict(attrs), [N("ModuleSettings", children=[N("Mods")])])
    return lsf_bytes([N("MetaData", children=[m])], method=3)


def write_save(
    folder: Path,
    name: str,
    info: dict[str, Any],
    meta_attrs: dict[str, tuple[int, Any]],
    webp_inside: bool = True,
    webp_sibling: bool = False,
    extra: bytes = b"",
) -> Path:
    d = folder / f"Player-123__{name}"
    d.mkdir(parents=True)
    files = {
        "meta.lsf": (meta(**meta_attrs), 3),
        "SaveInfo.json": (json.dumps(info).encode(), 3),
    }
    if webp_inside:
        files[f"{name}.WebP"] = (WEBP, 3)
    if extra:
        files["Globals.lsf"] = (extra, 0)
    lsv = d / f"{name}.lsv"
    lsv.write_bytes(lspk_bytes(files))
    if webp_sibling:
        lsv.with_suffix(".WebP").write_bytes(WEBP + b" sibling")
    return lsv


def info(name: str, levels: list[int], difficulty: Any) -> dict[str, Any]:
    return {
        "Save Name": name,
        "Game Version": "4.1.1.7631656",
        "Current Level": "WLD_Main_A",
        "Difficulty": difficulty,
        "Active Party": {"Characters": [{"Level": lv} for lv in levels]},
    }


T0 = 1_795_737_444


def test_honour_save(tmp_path: Path) -> None:
    lsv = write_save(
        tmp_path, "HonourMode",
        info("HonourMode", [6, 6, 5], ["DifficultyHard", "RulesetHonour"]),
        {"SaveTime": (5, T0), "TimeStamp": (5, 144241), "SaveGameType": (4, 3),
         "LeaderName": (22, "Tav"), "Level": (22, "CRE_Main_A")},
        webp_sibling=True,
    )  # fmt: skip
    s = read_summary(lsv)
    assert s.error is None
    assert (s.name, s.folder) == ("HonourMode", "Player-123__HonourMode")
    assert s.honour is True and s.save_type == 3
    assert (s.party_level, s.party_size) == (6, 3)
    assert s.saved_at == datetime.datetime.fromtimestamp(T0, datetime.UTC)
    assert s.timestamp_s == 144241
    assert (s.game_version, s.level, s.leader) == ("4.1.1.7631656", "WLD_Main_A", "Tav")
    assert s.difficulty == ["DifficultyHard", "RulesetHonour"]
    assert s.thumbnail == lsv.with_suffix(".WebP")
    assert read_thumbnail(s) == WEBP + b" sibling"


def test_normal_save_with_sparse_metadata(tmp_path: Path) -> None:
    lsv = write_save(
        tmp_path, "AutoSave_3",
        {"Difficulty": "DifficultyMedium", "Active Party": {"Characters": [{"Level": "?"}]}},
        {"Level": (22, "SCL_Main_A")},
    )  # fmt: skip
    s = read_summary(lsv)
    assert s.name == "AutoSave_3"  # no "Save Name": the file name
    assert s.honour is False and s.saved_at is None and s.party_level is None
    assert s.difficulty == ["DifficultyMedium"] and s.level == "SCL_Main_A"
    assert s.thumbnail is None
    assert read_thumbnail(lsv) == WEBP  # from inside the package


def test_save_without_thumbnail_or_party(tmp_path: Path) -> None:
    lsv = write_save(tmp_path, "Bare", {}, {"SaveTime": (5, T0)}, webp_inside=False)
    s = read_summary(lsv)
    assert s.party_size == 0 and s.difficulty == [] and s.honour is False
    assert read_thumbnail(lsv) is None


def test_broken_save_is_listed_with_error(tmp_path: Path) -> None:
    d = tmp_path / "Player__Broken"
    d.mkdir()
    (d / "Broken.lsv").write_bytes(b"not a package")
    s = read_summary(d / "Broken.lsv")
    assert s.error == "unreadable" and s.detail and s.name == "Broken"
    assert read_thumbnail(s) is None


def test_list_saves_newest_first(tmp_path: Path) -> None:
    old = write_save(tmp_path, "Old", info("Old", [1], []), {"SaveTime": (5, T0 - 1000)})
    new = write_save(tmp_path, "New", info("New", [2], []), {"SaveTime": (5, T0)})
    (tmp_path / "loose.txt").write_text("x")
    (tmp_path / "Player__Empty").mkdir()
    names = [s.name for s in list_saves(tmp_path)]
    assert names == ["New", "Old"]
    assert old.exists() and new.exists()
    assert list_saves(tmp_path / "missing") == []


def test_listing_reads_only_metadata(tmp_path: Path) -> None:
    """M1-09 acceptance, synthetic: 50 saves with 5 MB of Globals each, well under 2 s."""
    big = os.urandom(5 * 2**20)
    for i in range(50):
        write_save(tmp_path, f"Save_{i:02d}", info(f"Save {i}", [3, 3], []),
                   {"SaveTime": (5, T0 + i)}, extra=big)  # fmt: skip
    t = time.perf_counter()
    saves = list_saves(tmp_path)
    elapsed = time.perf_counter() - t
    assert len(saves) == 50 and saves[0].name == "Save 49"
    assert elapsed < 2.0, elapsed


def test_listing_leaves_saves_untouched(tmp_path: Path) -> None:
    lsv = write_save(tmp_path, "S", info("S", [1], []), {"SaveTime": (5, T0)}, webp_sibling=True)
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in lsv.parent.iterdir()}
    list_saves(tmp_path)
    read_thumbnail(lsv)
    after = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in lsv.parent.iterdir()}
    assert after == before


@pytest.mark.private
def test_local_saves_speed() -> None:
    """M1-09 acceptance on the developer PC (BG3C_CHECK_LOCAL_INSTALL=1): real saves, read-only;
    the time is scaled to 50 saves."""
    if os.environ.get("BG3C_CHECK_LOCAL_INSTALL") != "1":
        pytest.skip("BG3C_CHECK_LOCAL_INSTALL not set")
    folder = savegames_dir()
    assert folder is not None
    t = time.perf_counter()
    saves = list_saves(folder)
    elapsed = time.perf_counter() - t
    assert saves and all(s.error is None for s in saves)
    assert elapsed / len(saves) * 50 < 2.0, (elapsed, len(saves))
