"""Snapshot store (M1-10) on synthetic saves."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from bg3chronicles.jobs import Cancelled, CancelToken
from bg3chronicles.snapshots import SnapshotStore
from bg3chronicles.snapshots.store import slug
from tests.synth.save import HANDLES, LOOKUP, build_save

WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 thumb"


@pytest.fixture
def save(tmp_path: Path) -> Path:
    folder = tmp_path / "game-saves" / "Player__Synthetic"
    folder.mkdir(parents=True)
    lsv = build_save(folder / "Synthetic.lsv")
    lsv.with_suffix(".WebP").write_bytes(WEBP)
    return lsv


def test_import_writes_snapshot(save: Path, tmp_path: Path) -> None:
    store = SnapshotStore.open(tmp_path / "campaign", campaign_id="camp-1")
    before = save.read_bytes()
    events: list[tuple[str, int, int]] = []
    res = store.import_save(save, "Sessione 04", loca=dict(HANDLES), lookup=LOOKUP,
                            progress=lambda *e: events.append(e))  # fmt: skip
    assert res.status == "imported"
    m = res.meta
    sid = m["snapshot_id"]
    assert sid == "2025-11-27T10-40_sessione-04"
    assert m["schema_version"] == 1 and m["campaign_id"] == "camp-1"
    assert m["session_label"] == "Sessione 04" and m["save_name"] == "Synthetic"
    assert m["save_time"] == "2025-11-27T10:40:00Z" and m["created_at"].endswith("Z")
    assert m["lsv_file"] == "save/Synthetic.lsv" and m["game_version"] == "v4.1.1.0000000"
    assert m["extraction"] == {"status": "done", "texts": True, "lookup": True}
    d = store.path(sid)
    assert (d / "save" / "Synthetic.lsv").read_bytes() == before == save.read_bytes()
    assert (d / "thumbnail.webp").read_bytes() == WEBP
    assert {p.name for p in d.iterdir()} == {
        "meta.json", "save", "thumbnail.webp", "state.json", "state_text.json",
        "dialogs_text.json", "characters.json",
    }  # fmt: skip
    assert json.loads((d / "state.json").read_text(encoding="utf-8"))["leader"] == "Tav il Grigio"
    assert store.meta(sid) == m
    assert [e["snapshot_id"] for e in store.snapshots()] == [sid]
    assert [p for p, _, _ in events][-1] == "done" and ("copy", 0, save.stat().st_size) in events
    assert not list(store.dir.glob(".importing-*"))


def test_duplicate_is_refused(save: Path, tmp_path: Path) -> None:
    store = SnapshotStore.open(tmp_path / "campaign")
    first = store.import_save(save)
    again = store.import_save(save, "altra etichetta")
    assert again.status == "duplicate"
    assert again.meta["snapshot_id"] == first.meta["snapshot_id"]
    assert len(store.snapshots()) == 1
    assert len([p for p in store.dir.iterdir()]) == 1
    # a copy with another name is still the same save
    other = save.parent / "Copy.lsv"
    shutil.copy2(save, other)
    assert store.import_save(other).status == "duplicate"


def test_index_rebuilds_identical(save: Path, tmp_path: Path) -> None:
    root = tmp_path / "campaign"
    store = SnapshotStore.open(root)
    store.import_save(save, "Sessione 03")
    second = save.parent / "Second.lsv"
    second.write_bytes(save.read_bytes() + b"\0")  # different hash, same save time
    res = store.import_save(second, "Sessione 03", extract=False)
    assert res.meta["snapshot_id"] == "2025-11-27T10-40_sessione-03-2"
    assert res.meta["extraction"]["status"] == "skipped"
    original = store.index_path.read_bytes()
    store.index_path.unlink()
    reopened = SnapshotStore.open(root)
    assert reopened.index_path.read_bytes() == original
    store.index_path.write_text("{broken", encoding="utf-8")
    assert SnapshotStore.open(root).index_path.read_bytes() == original
    store.index_path.write_text('{"schema_version": 99, "snapshots": []}', encoding="utf-8")
    assert len(store.snapshots()) == 2
    assert store.index_path.read_bytes() == original


def test_rebuild_skips_foreign_folders(save: Path, tmp_path: Path) -> None:
    store = SnapshotStore.open(tmp_path / "campaign")
    store.import_save(save)
    (store.dir / "notes").mkdir()
    (store.dir / "bad").mkdir()
    (store.dir / "bad" / "meta.json").write_text("{nope", encoding="utf-8")
    (store.dir / "future").mkdir()
    (store.dir / "future" / "meta.json").write_text('{"schema_version": 2}', encoding="utf-8")
    (store.dir / ".importing-dead").mkdir()
    reopened = SnapshotStore.open(store.root)
    assert len(reopened.rebuild_index()) == 1
    assert not (store.dir / ".importing-dead").exists()


def test_cancel_during_copy_leaves_nothing(save: Path, tmp_path: Path) -> None:
    store = SnapshotStore.open(tmp_path / "campaign")
    token = CancelToken()

    def progress(phase: str, done: int, total: int) -> None:
        if phase == "copy" and done > 0:
            token.cancel()

    big = save.parent / "Big.lsv"
    big.write_bytes(save.read_bytes() + bytes(3 << 20))  # several chunks
    with pytest.raises(Cancelled):
        store.import_save(big, progress=progress, cancel=token)
    assert store.snapshots() == [] and list(store.dir.iterdir()) == []


def test_broken_save_is_kept_with_failed_extraction(tmp_path: Path) -> None:
    lsv = tmp_path / "Broken.lsv"
    lsv.write_bytes(b"not a package at all")
    store = SnapshotStore.open(tmp_path / "campaign")
    res = store.import_save(lsv, "rotto")
    assert res.status == "imported"
    assert res.meta["extraction"]["status"] == "failed" and res.meta["save_time"] is None
    assert res.meta["snapshot_id"].endswith("_rotto")
    assert not (store.path(res.meta["snapshot_id"]) / "thumbnail.webp").exists()


def test_import_job(save: Path, tmp_path: Path) -> None:
    store = SnapshotStore.open(tmp_path / "campaign")
    job = store.import_job(save, "S", extract=False).start()
    assert job.wait(30) and job.state == "done"
    assert job.result is not None and job.result.status == "imported"


def test_slug() -> None:
    assert slug("Sessione 04 — la cripta!") == "sessione-04-la-cripta"
    assert slug("***") == ""
