"""The campaign timeline (M3-12): sessions, saves and events with an estimated game time."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from bg3chronicles import atlas
from bg3chronicles import events as E
from bg3chronicles.sessions import SessionStore
from bg3chronicles.snapshots import SnapshotStore
from tests.unit.test_api import AUTH, make
from tests.unit.test_events import store as store

ROOT = Path(__file__).resolve().parents[2]


def at(hour: int, minute: int = 0, day: int = 3) -> dt.datetime:
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=dt.UTC)


def test_game_clock() -> None:
    # saves at 20:00 and 22:00, a session from 21:00; at 23:00 only 1800 s more: a reload
    clock = atlas.GameClock([(at(20), 400), (at(22), 1000), (at(23), 2800)], [at(21)])
    assert clock(None) is None and atlas.GameClock([])(at(22)) is None
    assert clock(at(19)) == -3200  # before the first anchor: with real time
    assert clock(at(20, 30)) == 400 and clock(at(21)) == 400  # the game was closed: still
    assert clock(at(21, 30)) == 700  # between two anchors: linear
    assert clock(at(22, 30)) == 1900
    assert clock(at(23, 10)) == 3400  # after the last one: with real time
    # a reload that brings game time back never brings the timeline back
    back = atlas.GameClock([(at(22), 1000), (at(23), 500), (at(23, 30), 2000)])
    assert back(at(23)) == 1000 and back(at(23, 15)) == 1500
    # a session start with no save before it adds no anchor
    assert atlas.GameClock([(at(22), 1000)], [at(21)])(at(21)) == -2600


def test_view(store: SessionStore) -> None:
    view = atlas.view(store)
    assert view["game_time"] is True
    s04, s05 = view["sessions"]
    assert (s04["session_id"], s04["number"], s04["nominal"]) == ("2026-12-03_s04", 4, False)
    assert s04["snapshots"] == ["s04"] and s04["game_days"] is None  # the states have no game_day
    assert s05["snapshots"] == ["s05"]
    saves = {x["snapshot_id"]: x for x in view["snapshots"]}
    assert saves["s03"]["session_id"] is None and saves["s04"]["session_id"] == "2026-12-03_s04"
    assert saves["s04"]["game_time_s"] == 30 and saves["s04"]["game_s"] == 30
    # the order of game time is the order of real time, sessions and events included
    marks = sorted(
        [(s["start"], s["game_from"]) for s in view["sessions"]]
        + [(s["end"], s["game_to"]) for s in view["sessions"]]
        + [(x["at"], x["game_s"]) for x in view["snapshots"]]
        + [(e["at"], e["game_s"]) for e in view["events"]]
    )
    games = [g for _, g in marks]
    assert games == sorted(games)
    assert all(e["salience"] >= 2 for e in view["events"])
    assert len(atlas.view(store, min_salience=3)["events"]) < len(view["events"])
    assert view["quest_titles"] == {"Q2": "La seconda missione", "Q4": "Fourth"}


def test_session_without_times(tmp_path: Path) -> None:
    store = SessionStore.open(SnapshotStore.open(tmp_path / "campaign"))
    store.create(number=1, played_on="2026-11-19")
    view = atlas.view(store)
    (s,) = view["sessions"]
    assert s["nominal"] and s["start"] == "2026-11-19T19:00:00.000Z"
    assert s["end"] == "2026-11-19T22:00:00.000Z" and s["game_from"] is None
    assert view["snapshots"] == [] and view["events"] == [] and view["game_time"] is False


def test_unreadable_state(store: SessionStore) -> None:
    (store.snapshots.path("s05") / "state.json").write_text("{", "utf-8")
    saves = {x["snapshot_id"]: x for x in atlas.view(store)["snapshots"]}
    assert saves["s05"]["game_time_s"] is None and saves["s05"]["game_s"] is not None
    (store.snapshots.path("s05") / "state.json").unlink()
    assert {x["snapshot_id"]: x for x in atlas.view(store)["snapshots"]}["s05"]["game_day"] is None


def test_api(store: SessionStore, tmp_path: Path) -> None:
    c, _ = make(tmp_path, campaign=store.snapshots)
    r = c.get("/api/events/timeline", headers=AUTH)
    body = r.json()
    assert r.status_code == 200 and [s["number"] for s in body["sessions"]] == [4, 5]
    assert len(body["snapshots"]) == 3 and all("game_s" in e for e in body["events"])


def test_frontend_has_a_message_per_kind() -> None:
    for lang in ("en", "it"):
        messages = json.loads((ROOT / "frontend" / "messages" / f"{lang}.json").read_text("utf-8"))
        for kind in E.KINDS:
            assert "timeline_event_" + kind.replace(".", "_") in messages, (lang, kind)
