"""Shared reads of the game's files (ADR-018): the game must be able to rename and delete a save
while the app reads it."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import BinaryIO

import pytest

from bg3chronicles.fileshare import open_shared
from bg3chronicles.formats.lspk import Package
from bg3chronicles.save import read_summary
from bg3chronicles.snapshots.store import SnapshotStore
from tests.synth.writers import lspk_bytes

windows = pytest.mark.skipif(sys.platform != "win32", reason="sharing modes are Windows only")
DATA = bytes(range(256)) * 4096  # 1 MiB


def _file(tmp_path: Path) -> Path:
    p = tmp_path / "HonourMode.lsv"
    p.write_bytes(DATA)
    return p


def test_reads_the_file(tmp_path: Path) -> None:
    with open_shared(_file(tmp_path)) as f:
        assert f.read() == DATA


def test_missing_file_is_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError) as err:
        open_shared(tmp_path / "nope.lsv")
    assert err.value.filename == str(tmp_path / "nope.lsv")


def test_a_folder_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(OSError):
        open_shared(tmp_path).read()


@windows
def test_the_game_can_rename_while_we_read(tmp_path: Path) -> None:
    """The measured sequence: ``.lsv`` → ``.lsv.old``, new ``.lsv``, ``.lsv.old`` deleted."""
    p = _file(tmp_path)
    old = p.with_name(p.name + ".old")
    with open_shared(p) as f:
        head = f.read(1000)
        os.replace(p, old)  # would fail with a plain open()
        p.write_bytes(b"new save")
        old.unlink()
        assert head + f.read() == DATA  # still the bytes of the save we opened
    assert p.read_bytes() == b"new save"
    assert not old.exists()


@windows
def test_plain_open_blocks_the_rename(tmp_path: Path) -> None:
    """Why the helper exists: Python's open() does not share deleting."""
    p = _file(tmp_path)
    with open(p, "rb"), pytest.raises(PermissionError):
        os.replace(p, p.with_name(p.name + ".old"))


@windows
def test_package_does_not_block_the_game(tmp_path: Path) -> None:
    p = tmp_path / "HonourMode.lsv"
    p.write_bytes(lspk_bytes({"SaveInfo.json": (b"{}", 0)}))
    with Package(p) as pkg:
        os.replace(p, p.with_name(p.name + ".old"))
        assert pkg.read("SaveInfo.json") == b"{}"


@windows
def test_listing_and_import_open_shared(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The listing and the import read the game's files only through open_shared."""
    seen: list[str] = []
    real = open_shared

    def spy(path: str | os.PathLike[str]) -> BinaryIO:
        seen.append(Path(path).name)
        return real(path)

    import bg3chronicles.formats.lspk as lspk
    import bg3chronicles.save.listing as listing
    import bg3chronicles.snapshots.store as store

    for mod in (lspk, listing, store):
        monkeypatch.setattr(mod, "open_shared", spy)
    slot = tmp_path / "saves" / "X__HonourMode"
    slot.mkdir(parents=True)
    lsv = slot / "HonourMode.lsv"
    lsv.write_bytes(lspk_bytes({"SaveInfo.json": (b"{}", 0)}))
    (slot / "HonourMode.WebP").write_bytes(b"RIFF")
    read_summary(lsv)
    SnapshotStore.open(tmp_path / "campaign").import_save(lsv, extract=False)
    assert "HonourMode.lsv" in seen and "HonourMode.WebP" in seen
