"""The time model of sessions (M3-01, ADR-014): intervals, derived snapshots, overrides and the
migration of ``session.json`` from schema 1."""

from __future__ import annotations

import datetime
import json
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles.schemas import SNAPSHOT_META_SCHEMA_VERSION
from bg3chronicles.sessions import SessionError, SessionStore
from bg3chronicles.sessions import intervals as I
from bg3chronicles.snapshots import SnapshotStore
from tests.unit.test_sessions import add_snapshot


def snap(sid: str, when: str, run: str | None = "run-a") -> dict[str, Any]:
    return {"snapshot_id": sid, "save_time": when, "run_id": run}


def rec(start: str, seconds: float) -> dict[str, Any]:
    return {"start_time": start, "duration_s": seconds}


def sess(sid: str, **kw: Any) -> dict[str, Any]:
    return {"session_id": sid, "played_on": kw.pop("played_on", "2026-12-03"), **kw}


SNAPS = [
    snap("s03", "2026-11-26T23:57:24Z"),
    snap("in1", "2026-12-03T22:28:32Z"),
    snap("s04", "2026-12-04T00:10:40Z"),
    snap("late", "2026-12-04T00:24:00Z"),  # the exit save, 13 min after the recording
    snap("other", "2026-12-03T23:00:00Z", run="run-b"),
    snap("s05", "2026-12-10T23:49:28Z"),
]


def test_helpers() -> None:
    assert I.parse(None) is None and I.parse("soon") is None
    naive = I.parse("2026-12-03T21:00:00")
    assert naive is not None and naive.tzinfo is datetime.UTC
    when = I.parse("2026-12-10T23:38:37.561Z")
    assert when is not None and I.iso_ms(when) == "2026-12-10T23:38:37.561Z"
    times = [I.parse(t) for t in ("2026-12-03T21:00:00Z", "2026-12-03T23:59:00Z",
                                  "2026-12-04T04:30:00Z", "2026-12-04T01:00:00Z")]  # fmt: skip
    groups = I.evenings(t for t in times if t)
    assert [len(g) for g in groups] == [3, 1]  # 3 h without a save: another evening
    assert I.play_day(None) is None and I.play_day("bad") is None
    assert [e["snapshot_id"] for e in I.ours(SNAPS, "run-a")] == ["s03", "in1", "s04", "late",
                                                                  "s05"]  # fmt: skip
    assert len(I.ours(SNAPS, None)) == 6
    a = {"start": "2026-12-03T21:00:00Z", "end": "2026-12-03T23:00:00Z"}
    assert I.overlaps(a, {"start": "2026-12-03T22:00:00Z", "end": "2026-12-04T01:00:00Z"})
    assert not I.overlaps(a, {"start": "2026-12-03T23:00:00Z", "end": "2026-12-04T01:00:00Z"})
    assert not I.overlaps(a, {"start": None, "end": None})


def test_recording_interval_and_snapshots() -> None:
    s = sess("04", recording=rec("2026-12-03T21:25:07.542Z", 9946.6))
    got = I.derive([s], SNAPS, "run-a")["04"]
    # the exit save 13 minutes after the recording stretches the interval (same evening)
    assert got["interval"] == {"start": "2026-12-03T21:25:07.542Z",
                               "end": "2026-12-04T00:24:00.000Z", "precision": "exact",
                               "sources": ["recording"]}  # fmt: skip
    assert got["snapshots_inside"] == ["in1", "s04", "late"]  # "other" is another playthrough
    assert (got["snapshot_before"], got["snapshot_after"]) == ("s03", "late")
    assert got["derived"] == {"snapshot_before": "s03", "snapshot_after": "late"}


def test_exit_save_within_the_margin() -> None:
    snaps = [snap("b", "2026-12-03T20:00:00Z"), snap("exit", "2026-12-03T22:10:00Z"),
             snap("next", "2026-12-04T03:00:00Z")]  # fmt: skip
    s = sess("x", recording=rec("2026-12-03T21:00:00Z", 3600))
    got = I.derive([s], snaps)["x"]
    assert got["interval"]["end"] == "2026-12-03T22:10:00.000Z" and got["snapshots_inside"] == [
        "exit"]  # fmt: skip


def test_next_session_caps_the_snapshots() -> None:
    first = sess("a", recording=rec("2026-12-03T21:00:00Z", 3600))
    second = sess("b", interval={"start": "2026-12-03T22:05:00Z", "end": "2026-12-03T23:00:00Z",
                                 "precision": "exact", "sources": ["manual"]})  # fmt: skip
    snaps = [snap("x", "2026-12-03T22:03:00Z"), snap("y", "2026-12-03T22:07:00Z")]
    got = I.derive([first, second], snaps)
    assert got["a"]["snapshots_inside"] == ["x"]  # "y" is in the next session
    assert got["b"]["snapshots_inside"] == ["y"] and got["b"]["snapshot_before"] == "x"


def test_saves_and_day_precision() -> None:
    s = sess("05", played_on="2026-12-10")
    got = I.derive([s], SNAPS, "run-a")["05"]
    assert got["interval"]["precision"] == "saves" and got["interval"]["sources"] == ["saves"]
    assert got["snapshots_inside"] == ["s05"] and got["snapshot_before"] == "late"
    none = I.derive([sess("01", played_on="2026-11-21")], SNAPS, "run-a")["01"]
    assert none["interval"] == {"start": None, "end": None, "precision": "day", "sources": []}
    assert none["snapshots_inside"] == [] and none["snapshot_after"] is None
    # only what is chosen by hand counts, and "before" comes from it
    forced = sess("01", played_on="2026-11-21", overrides={"snapshot_after": "s04"})
    got = I.derive([forced], SNAPS, "run-a")["01"]
    assert (got["snapshot_before"], got["snapshot_after"]) == ("in1", "s04")


def test_saves_of_a_recorded_session_are_not_another_evening() -> None:
    recorded = sess("a", recording=rec("2026-12-03T21:25:07Z", 9946.6))
    bare = sess("b", played_on="2026-12-03")
    got = I.derive([recorded, bare], SNAPS, "run-a")
    assert got["b"]["interval"]["precision"] == "day" and got["a"]["snapshot_after"] == "late"


def test_overrides_win() -> None:
    s = sess("04", recording=rec("2026-12-03T21:25:07Z", 9946.6),
             overrides={"snapshot_before": "s03", "snapshot_after": "s04"})  # fmt: skip
    got = I.derive([s], SNAPS, "run-a")["04"]
    assert (got["snapshot_before"], got["snapshot_after"]) == ("s03", "s04")
    assert got["derived"]["snapshot_after"] == "late"


# ----------------------------------------------------------------------------- store


@pytest.fixture
def snaps(tmp_path: Path) -> SnapshotStore:
    store = SnapshotStore.open(tmp_path / "campaign")
    add_snapshot(store, "s03", "2026-11-27T22:41:00Z", game_time=20)
    add_snapshot(store, "s04", "2026-12-03T23:59:00Z", game_time=30)
    add_snapshot(store, "s05", "2026-12-10T23:00:00Z", game_time=40)
    return store


def test_store_overlap_and_interval(snaps: SnapshotStore) -> None:
    store = SessionStore.open(snaps)
    a = store.create(number=4, played_on="2026-12-03")
    b = store.create(number=5, played_on="2026-12-10")
    assert (a["snapshot_after"], b["snapshot_before"], b["snapshot_after"]) == ("s04", "s04",
                                                                                "s05")  # fmt: skip
    with pytest.raises(SessionError) as err:
        store.update(b["session_id"], interval={"start": "2026-12-03T23:00:00Z",
                                                "end": "2026-12-10T23:30:00Z"})  # fmt: skip
    assert err.value.code == "session_overlap" and err.value.params == {"other": a["session_id"]}
    with pytest.raises(SessionError, match="session_bad_interval"):
        store.update(b["session_id"], interval={"start": "nope", "end": None})
    u = store.update(b["session_id"], interval={"start": "2026-12-10T20:00:00+01:00",
                                                "end": "2026-12-10T23:30:00Z"})  # fmt: skip
    assert u["interval"]["start"] == "2026-12-10T19:00:00.000Z"
    assert u["interval"]["sources"] == ["manual"] and u["interval"]["precision"] == "saves"
    assert store.update(b["session_id"], interval=None)["interval"]["sources"] == ["saves"]


def test_index_follows_the_snapshots(snaps: SnapshotStore) -> None:
    store = SessionStore.open(snaps)
    s = store.create(number=5, played_on="2026-12-10")
    assert store.get(s["session_id"])["snapshots_inside"] == ["s05"]
    add_snapshot(snaps, "s05b", "2026-12-10T23:30:00Z", game_time=45)  # imported later
    again = store.get(s["session_id"])
    assert again["snapshots_inside"] == ["s05", "s05b"] and again["snapshot_after"] == "s05b"
    index = json.loads(store.index_path.read_text("utf-8"))
    assert index["schema_version"] == 2 and index["key"]
    assert index["sessions"][0]["snapshots_inside"] == ["s05", "s05b"]


def _v1(store: SessionStore, sid: str, number: int, day: str, before: str | None,
        after: str | None, **extra: Any) -> None:  # fmt: skip
    folder = store.dir / sid
    folder.mkdir(parents=True)
    data = {"schema_version": 1, "session_id": sid, "number": number, "label": None,
            "played_on": day, "created_at": "2026-12-04T10:00:00Z", "snapshot_before": before,
            "snapshot_after": after, "recording": None, "transcript": None, "drafts": [],
            **extra}  # fmt: skip
    (folder / "session.json").write_text(json.dumps(data), encoding="utf-8")


def test_migration_keeps_before_and_after(snaps: SnapshotStore) -> None:
    store = SessionStore(snaps)
    _v1(store, "2026-12-03_s04", 4, "2026-12-03", "s03", "s04",
        recording={"start_time": "2026-12-03T21:25:07.542Z", "duration_s": 9946.6})  # fmt: skip
    _v1(store, "2026-12-10_s05", 5, "2026-12-10", "s03", "s05")  # chosen oddly by hand
    _v1(store, "2026-11-21_s01", 1, "2026-11-21", None, None)  # no snapshots at all
    (store.dir / "index.json").write_text('{"schema_version": 1, "sessions": []}', "utf-8")
    opened = SessionStore.open(snaps)
    s04, s05, s01 = (opened.get(i) for i in ("2026-12-03_s04", "2026-12-10_s05",
                                              "2026-11-21_s01"))  # fmt: skip
    assert (s04["snapshot_before"], s04["snapshot_after"]) == ("s03", "s04")
    assert s04["overrides"] == {"snapshot_before": None, "snapshot_after": None}
    assert s04["interval"]["precision"] == "exact"
    assert (s05["snapshot_before"], s05["snapshot_after"]) == ("s03", "s05")
    assert s05["overrides"] == {"snapshot_before": "s03", "snapshot_after": None}
    assert s01["interval"]["precision"] == "day" and s01["snapshot_after"] is None
    saved = json.loads((opened.dir / "2026-12-10_s05" / "session.json").read_text("utf-8"))
    assert saved["schema_version"] == 2 and "snapshot_before" not in saved
    assert saved["logs"] == [] and saved["interval"]["precision"] == "saves"
    old = json.loads((opened.dir / "2026-12-10_s05" / "session.v1.json").read_text("utf-8"))
    assert old["schema_version"] == 1 and old["snapshot_before"] == "s03"
    assert opened.migrate() == []  # nothing left to migrate


# ----------------------------------------------------------------------------- snapshots


def test_snapshot_index_schema_3(tmp_path: Path) -> None:
    store = SnapshotStore.open(tmp_path / "campaign")
    folder = store.dir / "old"
    folder.mkdir()
    meta = {"schema_version": SNAPSHOT_META_SCHEMA_VERSION, "snapshot_id": "old",
            "save_time": "2026-12-03T23:59:00Z", "run_id": None, "load_id": None,
            "leader": None}  # fmt: skip
    (folder / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    (folder / "state.json").write_text(json.dumps({"game_time_s": 161122, "game_day": 19}),
                                       "utf-8")  # fmt: skip
    broken = store.dir / "broken"
    broken.mkdir()
    (broken / "meta.json").write_text(json.dumps({**meta, "snapshot_id": "broken"}), "utf-8")
    (broken / "state.json").write_text("[1, 2]", "utf-8")
    opened = SnapshotStore.open(tmp_path / "campaign")
    entry = {e["snapshot_id"]: e for e in opened.snapshots()}
    assert entry["old"]["game_time_s"] == 161122 and entry["old"]["game_day"] == 19
    assert entry["old"]["origin"] is None  # imported before M3-01: counts as "import"
    assert entry["broken"]["game_time_s"] is None
    assert json.loads((folder / "meta.json").read_text("utf-8"))["game_day"] == 19
    assert opened.backfill_game_clock() is False  # each snapshot is read once
    index = json.loads(opened.index_path.read_text("utf-8"))
    assert index["schema_version"] == 3 and "load_id" in index["snapshots"][0]
