"""Session store (M2-01) on hand-made snapshot folders."""

from __future__ import annotations

import datetime
import json
import shutil
from pathlib import Path
from typing import Any

import pytest
import send2trash

from bg3chronicles.schemas import SNAPSHOT_META_SCHEMA_VERSION
from bg3chronicles.sessions import SessionError, SessionStore
from bg3chronicles.sessions.store import play_day
from bg3chronicles.snapshots import SnapshotStore


def add_snapshot(
    store: SnapshotStore,
    sid: str,
    save_time: str,
    *,
    label: str | None = None,
    honour: bool = True,
    game_time: int | None = 100,
) -> None:
    folder = store.dir / sid
    folder.mkdir(parents=True)
    meta = {"schema_version": SNAPSHOT_META_SCHEMA_VERSION, "snapshot_id": sid,
            "save_time": save_time, "session_label": label, "honour": honour}  # fmt: skip
    (folder / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    if game_time is not None:
        (folder / "state.json").write_text(json.dumps({"game_time_s": game_time}), "utf-8")
    store.rebuild_index()


@pytest.fixture
def snaps(tmp_path: Path) -> SnapshotStore:
    return SnapshotStore.open(tmp_path / "campaign")


@pytest.fixture
def three(snaps: SnapshotStore) -> SnapshotStore:
    add_snapshot(snaps, "s02", "2026-11-20T21:00:00Z", game_time=10)
    add_snapshot(snaps, "s03", "2026-11-27T22:41:00Z", label="Sessione 03", game_time=20)
    add_snapshot(snaps, "s04", "2026-12-03T23:59:00Z", label="Sessione 04", game_time=30)
    return snaps


def test_empty_campaign_writes_nothing(snaps: SnapshotStore) -> None:
    store = SessionStore.open(snaps)
    assert store.sessions() == []
    assert not store.dir.exists()
    assert store.propose()["snapshot_after"] is None


def test_proposal_from_the_snapshots(three: SnapshotStore) -> None:
    p = SessionStore.open(three).propose()
    assert p["snapshot_after"] == "s04" and p["snapshot_before"] == "s03"
    assert p["number"] == 4  # from the label of the latest snapshot
    assert p["played_on"] == play_day("2026-12-03T23:59:00Z")


def test_play_day() -> None:
    when = datetime.datetime(2026, 12, 4, 1, 10).astimezone()  # 01:10 local time
    iso = when.astimezone(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert play_day(iso) == "2026-12-03"
    later = (when + datetime.timedelta(hours=6)).astimezone(datetime.UTC)
    assert play_day(later.strftime("%Y-%m-%dT%H:%M:%SZ")) == "2026-12-04"
    assert play_day(None) is None


def test_proposal_skips_another_playthrough(three: SnapshotStore) -> None:
    add_snapshot(three, "other", "2026-12-04T10:00:00Z", honour=False, game_time=5)
    p = SessionStore.open(three).propose()
    assert p["snapshot_after"] == "other" and p["snapshot_before"] is None
    assert p["number"] == 1


def test_create_list_and_get(three: SnapshotStore) -> None:
    store = SessionStore.open(three)
    s = store.create(label="  The goblin camp ")
    assert s["schema_version"] == 2 and s["number"] == 4 and s["label"] == "The goblin camp"
    assert s["session_id"] == f"{s['played_on']}_s04"
    assert s["snapshot_before"] == "s03" and s["snapshot_after"] == "s04"
    assert s["recording"] is None and s["transcript"] is None and s["drafts"] == []
    assert s["stages"] == {"snapshots": True, "recording": False, "transcript": False,
                           "drafts": False}  # fmt: skip
    assert s["missing"] == [] and s["created_at"].endswith("Z")
    assert s["overrides"] == {"snapshot_before": None, "snapshot_after": None}
    assert s["snapshots_inside"] == ["s04"] and s["interval"]["precision"] == "saves"
    saved = json.loads((store.path(s["session_id"]) / "session.json").read_text("utf-8"))
    assert "stages" not in saved and saved["label"] == "The goblin camp"
    assert "snapshot_after" not in saved and saved["interval"] == s["interval"]
    assert [e["session_id"] for e in store.sessions()] == [s["session_id"]]
    assert store.get(s["session_id"]) == s
    nxt = store.create(played_on="2026-12-10", snapshot_before=None, snapshot_after=None)
    assert nxt["number"] == 5 and nxt["session_id"] == "2026-12-10_s05"
    assert nxt["stages"]["snapshots"] is False
    assert [e["number"] for e in store.sessions()] == [4, 5]


def test_same_day_and_number_gets_a_new_folder(three: SnapshotStore) -> None:
    store = SessionStore.open(three)
    a = store.create(number=1, played_on="2026-12-01")
    store.update(a["session_id"], number=2)
    b = store.create(number=1, played_on="2026-12-01")
    assert b["session_id"] == "2026-12-01_s01-2"


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"number": 0}, "session_bad_number"),
        ({"number": True}, "session_bad_number"),
        ({"number": "4"}, "session_bad_number"),
        ({"played_on": "03/12/2026"}, "session_bad_date"),
        ({"played_on": "2026-02-30"}, "session_bad_date"),
        ({"label": "x" * 81}, "session_label_too_long"),
        ({"snapshot_after": "nope"}, "snapshot_not_found"),
        ({"snapshot_before": "s04"}, "session_same_snapshot"),
        ({"snapshot_before": "s04", "snapshot_after": "s02"}, "session_snapshots_order"),
    ],
)
def test_invalid_changes(three: SnapshotStore, changes: dict[str, Any], code: str) -> None:
    store = SessionStore.open(three)
    s = store.create()
    with pytest.raises(SessionError) as err:
        store.update(s["session_id"], **changes)
    assert err.value.code == code
    assert store.get(s["session_id"]) == s


def test_duplicate_number(three: SnapshotStore) -> None:
    store = SessionStore.open(three)
    store.create()
    with pytest.raises(SessionError) as err:
        store.create(number=4)
    assert err.value.code == "session_duplicate_number" and err.value.params == {"number": 4}


def test_update(three: SnapshotStore) -> None:
    store = SessionStore.open(three)
    s = store.create()
    u = store.update(s["session_id"], label="", number=7, played_on="2026-12-05",
                     snapshot_before="s02", snapshot_after="s03")  # fmt: skip
    assert u["session_id"] == s["session_id"] and u["label"] is None and u["number"] == 7
    assert (u["snapshot_before"], u["snapshot_after"]) == ("s02", "s03")
    back = store.update(s["session_id"], snapshot_before=None)  # back to the derived one
    # a day without saves: before is derived from the "after" chosen by hand
    assert back["snapshot_before"] == "s02" and back["overrides"]["snapshot_before"] is None
    with pytest.raises(SessionError, match="session_not_found"):
        store.update("missing", label="x")


def test_deleted_snapshot_is_reported_missing(three: SnapshotStore) -> None:
    store = SessionStore.open(three)
    store.create(snapshot_before="s02")  # an override: it can go missing
    shutil.rmtree(three.path("s02"))
    three.rebuild_index()
    entry = store.sessions()[0]
    assert entry["missing"] == ["s02"] and entry["stages"]["snapshots"] is False


def test_index_is_rebuilt(three: SnapshotStore) -> None:
    store = SessionStore.open(three)
    s = store.create()
    store.index_path.write_text("{broken", encoding="utf-8")
    again = SessionStore.open(three)
    assert [e["session_id"] for e in again.sessions()] == [s["session_id"]]
    store.index_path.unlink()
    assert [e["session_id"] for e in store.sessions()] == [s["session_id"]]
    (store.dir / "junk").mkdir()
    (store.dir / "junk" / "session.json").write_text("nope", encoding="utf-8")
    (store.dir / ".hidden").mkdir()
    assert len(store.rebuild_index()) == 1


def test_delete(three: SnapshotStore, monkeypatch: pytest.MonkeyPatch) -> None:
    store = SessionStore.open(three)
    a, b = store.create(), store.create(played_on="2026-12-10")
    moved: list[Path] = []
    monkeypatch.setattr(send2trash, "send2trash", lambda p: moved.append(Path(p)))
    assert store.delete(a["session_id"]) is True and moved == [store.path(a["session_id"])]

    def refuse(_: Any) -> None:
        raise OSError("no recycle bin")

    monkeypatch.setattr(send2trash, "send2trash", refuse)
    assert store.delete(b["session_id"]) is False and not store.path(b["session_id"]).exists()
    assert [e["session_id"] for e in store.sessions()] == [a["session_id"]]  # moved = mocked
    with pytest.raises(SessionError, match="session_not_found"):
        store.delete("nope")
    assert [x for x in three.snapshots()]  # snapshots untouched
