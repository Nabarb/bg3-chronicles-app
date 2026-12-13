"""Sessions worked out from what was played (M3-04): evenings as proposals, accepting one,
merging and splitting sessions; API and CLI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import send2trash

from bg3chronicles.schemas import SNAPSHOT_META_SCHEMA_VERSION
from bg3chronicles.sessions import SessionError, SessionStore
from bg3chronicles.sessions import chronicle as C
from bg3chronicles.sessions import evenings as E
from bg3chronicles.snapshots import SnapshotStore
from tests.unit.test_api import AUTH, make
from tests.unit.test_chronicle import rec, write_sitting


def snap(store: SnapshotStore, sid: str, save_time: str, load: str | None = None) -> None:
    folder = store.dir / sid
    folder.mkdir(parents=True)
    meta = {"schema_version": SNAPSHOT_META_SCHEMA_VERSION, "snapshot_id": sid,
            "save_time": save_time, "load_id": load, "run_id": "run-a"}  # fmt: skip
    (folder / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    (folder / "state.json").write_text(json.dumps({"game_time_s": 1}), "utf-8")
    store.rebuild_index()


def log(root: Path, name: str, first: str, last: str, saves: list[str] = ()) -> None:  # type: ignore[assignment]
    rows = [rec(0, first, "session_start", version="0.2.0")]
    rows += [rec(i + 1, s, "game_state", to="Save") for i, s in enumerate(saves)]
    rows.append(rec(len(rows), last, "game_state", to="Running"))
    write_sitting(root, name, rows)


@pytest.fixture(autouse=True)
def no_trash(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(path: Any) -> None:
        raise OSError("no recycle bin in tests")

    monkeypatch.setattr(send2trash, "send2trash", fail)


@pytest.fixture
def two_evenings(tmp_path: Path) -> SessionStore:
    """Snapshots captured on two evenings, a week apart."""
    snaps = SnapshotStore.open(tmp_path / "campaign")
    for i, t in enumerate(("19:40:00", "20:55:10", "22:10:00", "23:58:03")):
        snap(snaps, f"a{i}", f"2026-12-03T{t}Z", load="L1")
    snap(snaps, "b0", "2026-12-10T21:30:00Z", load="L2")
    snap(snaps, "b1", "2026-12-10T23:49:28Z", load="L3")
    return SessionStore.open(snaps)


def test_two_evenings_two_proposals(two_evenings: SessionStore, tmp_path: Path) -> None:
    got = E.proposals(two_evenings, tmp_path / "no-logs")
    assert [(p["key"], p["start"], p["end"], p["played_on"], p["snapshots"], p["number"])
            for p in got] == [
        ("20261203T194000", "2026-12-03T19:40:00.000Z", "2026-12-03T23:58:03.000Z",
         "2026-12-03", ["a0", "a1", "a2", "a3"], 1),
        ("20261210T213000", "2026-12-10T21:30:00.000Z", "2026-12-10T23:49:28.000Z",
         "2026-12-10", ["b0", "b1"], 1),
    ]  # fmt: skip


def test_one_load_is_one_sitting_across_a_long_pause(tmp_path: Path) -> None:
    snaps = SnapshotStore.open(tmp_path / "campaign")
    snap(snaps, "x", "2026-12-03T18:00:00Z", load="L")
    snap(snaps, "y", "2026-12-03T22:30:00Z", load="L")  # 4h30 later, the game never reloaded
    snap(snaps, "z", "2026-12-04T03:00:00Z", load="M")  # another load, 4h30 later
    snap(snaps, "w", "2026-12-04T04:00:00Z")  # no load_id: alone, but an hour later
    got = E.proposals(SessionStore.open(snaps), None)
    assert [p["snapshots"] for p in got] == [["x", "y"], ["z", "w"]]


def test_logs_join_their_saves_or_stand_alone(two_evenings: SessionStore, tmp_path: Path) -> None:
    root = tmp_path / "chronicle"
    # the save marker 90 s from a3: the same sitting, so the evening starts with the log
    log(root, "20261203190000", "2026-12-03 19:00:00.0000000", "2026-12-03 23:59:00.0000000",
        ["2026-12-03 23:59:33.0000000"])  # fmt: skip
    log(root, "20261217200000", "2026-12-17 20:00:00.0000000", "2026-12-17 22:00:00.0000000")
    got = E.proposals(two_evenings, root)
    assert [(p["start"], p["logs"]) for p in got] == [
        ("2026-12-03T19:00:00.000Z", ["20261203190000"]),
        ("2026-12-10T21:30:00.000Z", []),
        ("2026-12-17T20:00:00.000Z", ["20261217200000"]),
    ]


def test_accept(two_evenings: SessionStore, tmp_path: Path) -> None:
    root = tmp_path / "chronicle"
    log(root, "20261210212000", "2026-12-10 21:20:00.0000000", "2026-12-10 23:50:00.0000000")
    first, second = E.proposals(two_evenings, root)
    s = E.accept(two_evenings, first["key"], root)
    assert s["number"] == 1 and s["snapshots_inside"] == ["a0", "a1", "a2", "a3"]
    assert s["interval"]["precision"] == "saves"
    t = E.accept(two_evenings, second["key"], root, number=7)
    assert t["number"] == 7 and t["logs"][0]["log"] == "20261210212000"
    assert t["interval"]["sources"] == ["log"] and t["snapshots_inside"] == ["b0", "b1"]
    assert t["snapshot_before"] == "a3"
    assert E.proposals(two_evenings, root) == []
    with pytest.raises(SessionError, match="proposal_not_found"):
        E.accept(two_evenings, first["key"], root)


def test_two_evenings_on_one_day(tmp_path: Path) -> None:
    snaps = SnapshotStore.open(tmp_path / "campaign")
    snap(snaps, "noon", "2026-12-05T12:00:00Z", load="A")
    snap(snaps, "night", "2026-12-05T21:00:00Z", load="B")
    store = SessionStore.open(snaps)
    first, second = E.proposals(store, None)
    assert first["played_on"] == second["played_on"] == "2026-12-05"
    s = E.accept(store, first["key"], None)
    # derived from the day's saves it would be the last evening: set by hand to its own
    assert s["interval"]["sources"] == ["manual"] and s["snapshots_inside"] == ["noon"]
    t = E.accept(store, E.proposals(store, None)[0]["key"], None)
    assert t["snapshots_inside"] == ["night"]


def test_merge(two_evenings: SessionStore, tmp_path: Path) -> None:
    root = tmp_path / "chronicle"
    log(root, "20261210212000", "2026-12-10 21:20:00.0000000", "2026-12-10 22:00:00.0000000")
    keys = [p["key"] for p in E.proposals(two_evenings, root)]
    a = E.accept(two_evenings, keys[0], root)["session_id"]
    b = E.accept(two_evenings, keys[1], root)["session_id"]
    with pytest.raises(SessionError, match="session_merge_self"):
        E.merge(two_evenings, a, a)
    merged = E.merge(two_evenings, a, b)
    assert [s["session_id"] for s in two_evenings.sessions()] == [a]
    assert merged["interval"]["start"] == "2026-12-03T19:40:00.000Z"
    assert merged["interval"]["end"].startswith("2026-12-10T23:49:28")
    assert merged["logs"][0]["log"] == "20261210212000"
    assert C.copy_path(two_evenings, a, "20261210212000").is_file()
    assert len(C.events(two_evenings, a)) == 2 and not C.events_path(two_evenings, b).exists()
    c = two_evenings.create(number=9, played_on="2026-12-20")["session_id"]
    two_evenings.set_stage(c, "drafts", [{"kind": "cronaca"}])
    with pytest.raises(SessionError) as err:
        E.merge(two_evenings, a, c)
    assert err.value.code == "session_merge_material" and err.value.params == {"id": c}


def test_split(two_evenings: SessionStore, tmp_path: Path) -> None:
    root = tmp_path / "chronicle"
    log(root, "20261203193000", "2026-12-03 19:30:00.0000000", "2026-12-03 21:00:00.0000000")
    log(root, "20261203220000", "2026-12-03 22:00:00.0000000", "2026-12-03 23:59:00.0000000")
    keys = [p["key"] for p in E.proposals(two_evenings, root)]
    a = E.accept(two_evenings, keys[0], root)
    later = E.accept(two_evenings, keys[1], root)
    assert [lg["log"] for lg in a["logs"]] == ["20261203193000", "20261203220000"]
    with pytest.raises(SessionError, match="session_split_outside"):
        E.split(two_evenings, a["session_id"], "2026-12-05T00:00:00Z")
    with pytest.raises(SessionError, match="session_split_outside"):
        E.split(two_evenings, a["session_id"], "soon")
    with pytest.raises(SessionError, match="session_split_log"):
        E.split(two_evenings, a["session_id"], "2026-12-03T20:00:00Z")
    new = E.split(two_evenings, a["session_id"], "2026-12-03T21:30:00+00:00")
    first = two_evenings.get(a["session_id"])
    assert first["interval"]["end"] == new["interval"]["start"] == "2026-12-03T21:30:00.000Z"
    assert (first["number"], new["number"]) == (1, 2)
    assert two_evenings.get(later["session_id"])["number"] == 3  # moved up by one
    assert [lg["log"] for lg in first["logs"]] == ["20261203193000"]
    assert [lg["log"] for lg in new["logs"]] == ["20261203220000"]
    assert first["snapshots_inside"] == ["a0", "a1"] and new["snapshots_inside"] == ["a2", "a3"]
    assert len(C.events(two_evenings, new["session_id"])) == 2
    # a recording past the time cannot be split
    two_evenings.set_stage(new["session_id"], "recording",
                           {"start_time": "2026-12-03T21:40:00Z", "duration_s": 7000})  # fmt: skip
    with pytest.raises(SessionError, match="session_split_recording"):
        E.split(two_evenings, new["session_id"], "2026-12-03T23:00:00Z")


# ----------------------------------------------------------------------------- API and CLI


def test_api(two_evenings: SessionStore, tmp_path: Path) -> None:
    root = tmp_path / "chronicle"
    log(root, "20261203193000", "2026-12-03 19:30:00.0000000", "2026-12-03 21:00:00.0000000")
    log(root, "20261203220000", "2026-12-03 22:00:00.0000000", "2026-12-03 23:59:00.0000000")
    c, _ = make(tmp_path, campaign=two_evenings.snapshots, chronicle_root=lambda: root)
    got = c.get("/api/sessions/proposals", headers=AUTH).json()
    assert [p["key"] for p in got] == ["20261203T193000", "20261210T213000"]
    r = c.post("/api/sessions/proposals/nope", json={}, headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "proposal_not_found"
    a = c.post(f"/api/sessions/proposals/{got[0]['key']}", json={}, headers=AUTH)
    assert a.status_code == 201
    sid = a.json()["session_id"]
    b = c.post(f"/api/sessions/proposals/{got[1]['key']}", json={"number": 5},
               headers=AUTH).json()["session_id"]  # fmt: skip
    r = c.post(f"/api/sessions/{sid}/split", json={"at": "2026-12-03T21:30:00Z"}, headers=AUTH)
    assert r.status_code == 201 and r.json()["number"] == 2
    new = r.json()["session_id"]
    r = c.post(f"/api/sessions/{sid}/split", json={"at": "2026-12-09T21:30:00Z"}, headers=AUTH)
    assert r.status_code == 422 and r.json()["error"]["code"] == "session_split_outside"
    r = c.post(f"/api/sessions/{sid}/merge", json={"other": new}, headers=AUTH)
    assert r.status_code == 200 and len(two_evenings.get(sid)["logs"]) == 2
    two_evenings.set_stage(b, "transcript", {"model": "x"})
    r = c.post(f"/api/sessions/{sid}/merge", json={"other": b}, headers=AUTH)
    assert r.status_code == 409 and r.json()["error"]["code"] == "session_merge_material"


@pytest.mark.usefixtures("saves")
def test_cli(tmp_path: Path) -> None:
    from tests.unit.test_cli import run

    run("setup", "--ui-language", "en")
    camp = tmp_path / "Onore"
    run("campaign", str(camp))
    snaps = SnapshotStore.open(camp)
    snap(snaps, "a0", "2026-12-03T19:40:00Z", load="L1")
    snap(snaps, "a1", "2026-12-03T23:58:03Z", load="L1")
    snap(snaps, "b0", "2026-12-10T21:30:00Z", load="L2")
    none = str(tmp_path / "none")
    code, out, _ = run("session", "proposals", "--folder", none)
    rows = out.splitlines()
    assert code == 0 and len(rows) == 2 and rows[0].startswith("20261203T194000  2026-12-03")
    assert rows[0].endswith("2 snapshots, 0 logs  → session 1")
    code, out, _ = run("session", "proposals", "--folder", none, "--accept", "20261203T194000")
    assert code == 0 and out == "Session 1 created as 2026-12-03_s01.\n"
    run("session", "proposals", "--folder", none, "--accept", "20261210T213000")
    code, out, _ = run("session", "split", "2026-12-03_s01", "2026-12-03T21:00:00+00:00")
    assert code == 0 and out == "2026-12-03_s01 split: what came after is now 2026-12-03_s02.\n"
    code, out, _ = run("session", "merge", "2026-12-03_s01", "2026-12-03_s02")
    assert code == 0 and out == "2026-12-03_s02 merged into 2026-12-03_s01.\n"
    code, _, err = run("session", "split", "2026-12-03_s01", "never")
    assert code == 1 and "is not inside the session" in err
    assert run("session", "proposals", "--folder", none)[1] == "No evening without a session.\n"
    # a local time without offset is the user's own
    code, _, _ = run("session", "split", "2026-12-03_s01", "2026-12-03T21:00")
    assert code in (0, 1)


from tests.unit.test_cli import saves as saves  # noqa: E402  the fixture
