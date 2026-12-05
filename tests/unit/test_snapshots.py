"""Snapshot store (M1-10) on synthetic saves."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles.jobs import Cancelled, CancelToken
from bg3chronicles.schemas import STATE_TEXT_SCHEMA_VERSION
from bg3chronicles.snapshots import SnapshotError, SnapshotStore
from bg3chronicles.snapshots import store as store_module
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
        "dialogs_text.json", "characters.json", "portraits.json", "portraits",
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


# ----------------------------------------------------------------------------- delete (M1-26)


@pytest.fixture
def recycle_bin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The system's recycle bin stands in a temporary folder: tests never fill the real one."""
    bin_ = tmp_path / "recycle-bin"
    bin_.mkdir()

    def to_bin(path: str | Path) -> None:
        shutil.move(str(path), bin_ / Path(path).name)

    monkeypatch.setattr(store_module.send2trash, "send2trash", to_bin)
    return bin_


def test_delete_to_recycle_bin_and_import_again(
    save: Path, tmp_path: Path, recycle_bin: Path
) -> None:
    store = SnapshotStore.open(tmp_path / "campaign")
    before = save.read_bytes()
    sid = store.import_save(save, "Sessione 03").meta["snapshot_id"]
    assert store.delete(sid) is True
    assert store.snapshots() == [] and not store.path(sid).exists()
    assert (recycle_bin / sid / "meta.json").is_file()
    assert save.read_bytes() == before  # the original save is never touched
    assert store.import_save(save, "Sessione 03").status == "imported"
    with pytest.raises(SnapshotError) as err:
        store.delete("missing")
    assert err.value.code == "snapshot_not_found"


def test_delete_without_recycle_bin(
    save: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(path: str | Path) -> None:
        raise OSError("no recycle bin here")

    monkeypatch.setattr(store_module.send2trash, "send2trash", refuse)
    store = SnapshotStore.open(tmp_path / "campaign")
    sid = store.import_save(save).meta["snapshot_id"]
    assert store.delete(sid) is False
    assert not store.path(sid).exists() and store.snapshots() == []


# ----------------------------------------------------------------------------- regenerate (M1-27)


def _read(store: SnapshotStore, sid: str, name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((store.path(sid) / name).read_text(encoding="utf-8"))
    return data


def test_regenerate_with_lookup_tables(save: Path, tmp_path: Path) -> None:
    store = SnapshotStore.open(tmp_path / "campaign")
    meta = store.import_save(save, "Sessione 03", loca=dict(HANDLES)).meta
    sid = meta["snapshot_id"]
    assert meta["extraction"] == {"status": "done", "texts": True, "lookup": False}
    lsv = store.path(sid) / meta["lsv_file"]
    copy = lsv.read_bytes()
    events: list[tuple[str, int, int]] = []
    new = store.regenerate(sid, loca=dict(HANDLES), lookup=LOOKUP,
                           progress=lambda *e: events.append(e))  # fmt: skip
    assert new["extraction"] == {"status": "done", "texts": True, "lookup": True}
    assert {k: v for k, v in new.items() if k != "extraction"} == {
        k: v for k, v in meta.items() if k != "extraction"
    }
    assert store.meta(sid) == new and lsv.read_bytes() == copy
    assert _read(store, sid, "state_text.json")["items"]  # item names from the lookup tables
    assert [p for p, _, _ in events][-1] == "done" and events[0][0] == "hash"
    assert not list(store.dir.glob(".regenerating-*"))

    # without game texts the outputs that need them go away
    store.regenerate(sid)
    assert not (store.path(sid) / "dialogs_text.json").exists()
    assert store.meta(sid)["extraction"]["texts"] is False


def test_portraits_are_written_and_regenerated(save: Path, tmp_path: Path) -> None:
    store = SnapshotStore.open(tmp_path / "campaign")
    sid = store.import_save(save).meta["snapshot_id"]
    folder = store.path(sid)
    index = _read(store, sid, "portraits.json")
    assert [p["name"] for p in index["portraits"]] == ["Mercenaria", "Tav il Grigio"]
    assert all((folder / p["file"]).is_file() for p in index["portraits"])

    # a snapshot made before M1-28 has neither; regenerating adds them and drops stray files
    shutil.rmtree(folder / "portraits")
    (folder / "portraits.json").unlink()
    store.regenerate(sid)
    assert _read(store, sid, "portraits.json") == index
    (folder / "portraits" / "stale.webp").write_bytes(b"old")
    store.regenerate(sid)
    assert not (folder / "portraits" / "stale.webp").exists()
    assert len(list((folder / "portraits").iterdir())) == 2
    assert not list(store.dir.glob(".regenerating-*"))


def test_regenerate_upgrades_old_state_text(save: Path, tmp_path: Path) -> None:
    store = SnapshotStore.open(tmp_path / "campaign")
    sid = store.import_save(save, loca=dict(HANDLES), lookup=LOOKUP).meta["snapshot_id"]
    old = _read(store, sid, "state_text.json")
    old.pop("items")
    old["schema_version"] = 1
    (store.path(sid) / "state_text.json").write_text(json.dumps(old), encoding="utf-8")
    store.regenerate(sid, loca=dict(HANDLES), lookup=LOOKUP)
    text = _read(store, sid, "state_text.json")
    assert text["schema_version"] == STATE_TEXT_SCHEMA_VERSION and text["items"]


def test_regenerate_refuses_a_changed_or_missing_copy(save: Path, tmp_path: Path) -> None:
    store = SnapshotStore.open(tmp_path / "campaign")
    meta = store.import_save(save).meta
    sid = meta["snapshot_id"]
    lsv = store.path(sid) / meta["lsv_file"]
    lsv.write_bytes(lsv.read_bytes() + b"\0")
    with pytest.raises(SnapshotError) as err:
        store.regenerate(sid)
    assert err.value.code == "snapshot_copy_changed"
    lsv.unlink()
    with pytest.raises(SnapshotError) as err:
        store.regenerate(sid)
    assert err.value.code == "snapshot_copy_missing"


def test_failed_regeneration_keeps_the_old_outputs(
    save: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = SnapshotStore.open(tmp_path / "campaign")
    sid = store.import_save(save).meta["snapshot_id"]
    state = (store.path(sid) / "state.json").read_bytes()
    meta = store.meta(sid)

    def broken(*_: Any) -> None:
        raise ValueError("parser broke")

    monkeypatch.setattr(store_module, "extract_state", broken)
    with pytest.raises(SnapshotError) as err:
        store.regenerate(sid)
    assert err.value.code == "extraction_failed" and "parser broke" in err.value.params["error"]
    assert (store.path(sid) / "state.json").read_bytes() == state and store.meta(sid) == meta
    assert not list(store.dir.glob(".regenerating-*"))


def test_reimport_regenerates_the_existing_snapshot(save: Path, tmp_path: Path) -> None:
    store = SnapshotStore.open(tmp_path / "campaign")
    sid = store.import_save(save, "Sessione 03").meta["snapshot_id"]
    res = store.import_save(save, regenerate=True, loca=dict(HANDLES), lookup=LOOKUP)
    assert res.status == "regenerated" and res.meta["snapshot_id"] == sid
    assert res.meta["extraction"]["lookup"] is True
    assert len(store.snapshots()) == 1


def test_regenerate_all_and_jobs(save: Path, tmp_path: Path) -> None:
    store = SnapshotStore.open(tmp_path / "campaign")
    first = store.import_save(save, "A").meta
    second = save.parent / "Second.lsv"
    second.write_bytes(save.read_bytes() + b"\0")
    other = store.import_save(second, "B").meta
    (store.path(other["snapshot_id"]) / other["lsv_file"]).unlink()
    job = store.regenerate_all_job(lookup=LOOKUP).run()
    assert job.state == "done"
    assert job.result == {
        "regenerated": 1,
        "failed": [{"snapshot_id": other["snapshot_id"], "code": "snapshot_copy_missing"}],
    }
    one = store.regenerate_job(first["snapshot_id"]).run()
    assert one.state == "done" and one.result is not None
    assert one.result["extraction"]["lookup"] is False


def test_open_removes_interrupted_regenerations(tmp_path: Path) -> None:
    store = SnapshotStore.open(tmp_path / "campaign")
    (store.dir / ".regenerating-dead").mkdir()
    (store.dir / ".importing-dead").mkdir()
    SnapshotStore.open(tmp_path / "campaign")
    assert list(store.dir.iterdir()) == []
