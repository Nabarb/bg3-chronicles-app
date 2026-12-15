"""The campaign timeline (M3-12): sessions, saves and events with an estimated game time; the
session lanes (M3-13): speech, saves and the minor events of a session."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from bg3chronicles import atlas
from bg3chronicles import events as E
from bg3chronicles.campaign import config as cc
from bg3chronicles.schemas import STATE_TEXT_SCHEMA_VERSION
from bg3chronicles.sessions import SessionError, SessionStore
from bg3chronicles.sessions import chronicle as C
from bg3chronicles.sessions import transcript as T
from bg3chronicles.snapshots import SnapshotStore
from bg3chronicles.transcribe.engine import Options
from tests.synth.transcriber import FakeTranscriber
from tests.unit.test_api import AUTH, make
from tests.unit.test_chronicle import ANNIE, ANNIE_GAME, SHART, rec, who, write_sitting
from tests.unit.test_events import GOBLIN
from tests.unit.test_events import store as store
from tests.unit.test_sessions import add_snapshot
from tests.unit.test_timeline import session as recorded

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


# --------------------------------------------------------------------------- session lanes (M3-13)

VOLO = "CAMP_VoloOperation_ba7c506d-c743-5dc9-7d98-eeea7b4ef2a2"
FIRST = [
    rec(0, "2026-12-17 21:00:00.0000000", "session_start", version="0.3.0"),
    rec(1, "2026-12-17 21:00:10.0000000", "dialog_start", dialog=VOLO, instance=7),
    rec(2, "2026-12-17 21:00:40.0000000", "dialog_end", dialog=VOLO, instance=7),
    rec(3, "2026-12-17 21:00:50.0000000", "short_rest", who=who(ANNIE_GAME, "Annie")),
    rec(4, "2026-12-17 21:00:50.5000000", "short_rest", who=who(SHART, "Shadowheart")),
    rec(5, "2026-12-17 21:00:51.0000000", "short_rest", who=who(SHART, "Shadowheart")),
    rec(6, "2026-12-17 21:01:00.0000000", "game_state", to="Save"),
    rec(7, "2026-12-17 21:02:00.0000000", "item", item="Gold", who=who(ANNIE_GAME, "Annie")),
    rec(8, "2026-12-17 21:02:01.0000000", "item", item="Potion", who=who(ANNIE_GAME, "Annie")),
    rec(9, "2026-12-17 21:02:02.0000000", "item", item="Club", who=GOBLIN),
    rec(10, "2026-12-17 21:05:00.0000000", "dialog_start", dialog="Open", instance=8),
    rec(11, "2026-12-17 21:06:00.0000000", "quest", quest="Q9", step="s"),
    rec(12, "2026-12-17 21:07:00.0000000", "game_state", to="Save"),
    rec(13, "2026-12-17 21:10:00.0000000", "short_rest", who=who(ANNIE_GAME, "Annie")),
]  # fmt: skip
LATER = [  # reloaded from the save of 21:01: Q9 again
    rec(0, "2026-12-17 21:20:00.0000000", "session_start", version="0.3.0"),
    rec(1, "2026-12-17 21:25:00.0000000", "quest", quest="Q9", step="s"),
]  # fmt: skip


@pytest.fixture
def logged(tmp_path: Path) -> tuple[SessionStore, str]:
    snaps = SnapshotStore.open(tmp_path / "campaign")
    add_snapshot(snaps, "a", "2026-12-17T21:01:20Z", label="Rest")  # the save of 21:01
    add_snapshot(snaps, "b", "2026-12-17T21:15:00Z")  # no marker in the log
    (snaps.dir / "a" / "state.json").write_text('{"game_time_s": 50, "game_day": 3}', "utf-8")
    people = [cc.Character(ANNIE, "Annie", "player", "Calcalaida"),
              cc.Character(SHART, "Shadowheart", "companion")]  # fmt: skip
    cc.save(cc.CampaignConfig(players=[cc.Player("Calcalaida", "calc")], characters=people),
            snaps.root)  # fmt: skip
    store = SessionStore.open(snaps)
    root = tmp_path / "chronicle"
    write_sitting(root, "20261217210000", FIRST)
    write_sitting(root, "20261217212000", LATER)
    sid = store.create(number=6, played_on="2026-12-17")["session_id"]
    C.import_logs(store, sid, root, None, cc.load(snaps.root))
    return store, sid


def test_lanes_from_the_log(logged: tuple[SessionStore, str]) -> None:
    store, sid = logged
    d = atlas.lanes(store, sid)
    assert (d["number"], d["start"], d["nominal"], d["has_log"]) == (
        6, "2026-12-17T21:00:00.000Z", False, True)  # fmt: skip
    assert d["duration_s"] == 1500 and d["recording"] is None and d["speech"] == []
    # saves: the log's markers with their snapshot, then the snapshot the log has not
    assert [(s["t"], s["snapshot_id"], s["undone"]) for s in d["saves"]] == [
        (60, "a", False), (420, None, True), (900, "b", False)]  # fmt: skip
    assert d["saves"][0]["label"] == "Rest" and d["saves"][0]["game_day"] == 3
    minor = [e for e in d["events"] if e["salience"] == 1]
    assert [(e["kind"], e["t"], e["t_end"], e.get("undone", False)) for e in minor] == [
        ("dialog", 10, 40, False), ("rest.short", 50, None, False),
        ("item", 121, None, True), ("dialog", 300, None, True),
        ("rest.short", 600, None, True)]  # fmt: skip
    volo, rest = minor[:2]
    assert volo["data"] == {"dialog": "CAMP_VoloOperation", "end": "2026-12-17T21:00:40.000Z"}
    assert volo["session_id"] == sid and volo["time_quality"] == "exact"
    # one short rest of the party, its members resolved through campaign.toml
    assert [(a["name"], a.get("player")) for a in rest["actors"]] == [
        ("Annie", "Calcalaida"), ("Shadowheart", None)]  # fmt: skip
    assert minor[2]["data"] == {"item": "Potion"}  # gold and the goblin's club are left out
    # the index's events of the session, with their seconds
    steps = [e for e in d["events"] if e["kind"] == "quest.step"]
    assert [(e["t"], e.get("undone", False)) for e in steps] == [(360, True), (1500, False)]
    assert [e["t"] for e in d["events"]] == sorted(e["t"] for e in d["events"])


def test_lanes_from_the_recording(tmp_path: Path) -> None:
    store, sid = recorded(tmp_path)
    state = store.snapshots.path("s04") / "state.json"  # the index reads real dialogs only
    data = json.loads(state.read_text("utf-8"))
    data["dialogs"] = [d for d in data["dialogs"] if isinstance(d, dict)]
    state.write_text(json.dumps(data), "utf-8")
    T.transcribe_session(store, sid, FakeTranscriber(), Options(model="small"))
    d = atlas.lanes(store, sid)
    assert d["has_log"] is False and d["recording"]["offset_s"] == 0
    assert [t["number"] for t in d["recording"]["tracks"]] == [1, 2, 3]
    assert d["speech"][0] == {"track": 1, "t": 0.0, "end": 0.9, "text": "1-nabarb 0"}
    assert {line["track"] for line in d["speech"]} == {1, 2, 3}
    assert [(s["t"], s["snapshot_id"]) for s in d["saves"]] == [(300.0, "s04")]
    # without a log: the save's dialogs without rolls, estimated (with rolls: the index's rolls)
    dialogs = [e for e in d["events"] if e["kind"] == "dialog"]
    assert [(e["t"], e["data"]["dialog"], e["time_quality"]) for e in dialogs] == [
        (300.0, "Unnamed", "estimated")]  # fmt: skip


def test_lanes_without_times(tmp_path: Path) -> None:
    store = SessionStore.open(SnapshotStore.open(tmp_path / "campaign"))
    sid = store.create(number=1, played_on="2026-11-19")["session_id"]
    d = atlas.lanes(store, sid)
    assert d["nominal"] and d["duration_s"] == 3 * 3600
    assert d["saves"] == [] and d["events"] == [] and d["speech"] == []
    with pytest.raises(SessionError, match="session_not_found"):
        atlas.lanes(store, "nope")


def test_lanes_api(logged: tuple[SessionStore, str], tmp_path: Path) -> None:
    store, sid = logged
    c, _ = make(tmp_path / "app", campaign=store.snapshots)
    r = c.get(f"/api/events/sessions/{sid}", headers=AUTH)
    assert r.status_code == 200 and r.json()["session_id"] == sid
    assert len(r.json()["saves"]) == 3
    r = c.get("/api/events/sessions/nope", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "session_not_found"


def test_dialog_name() -> None:
    assert atlas._dialog_name(VOLO) == "CAMP_VoloOperation"
    assert atlas._dialog_name("Plain_name") == "Plain_name" and atlas._dialog_name(None) == ""


def test_frontend_has_the_minor_kinds() -> None:
    for lang in ("en", "it"):
        messages = json.loads((ROOT / "frontend" / "messages" / f"{lang}.json").read_text("utf-8"))
        for kind in ("dialog", "rest.short", "item"):
            assert "timeline_event_" + kind.replace(".", "_") in messages, (lang, kind)


# --------------------------------------------------------------------------- the instant (M3-14)


def _states(store: SessionStore) -> None:
    before = {"game_time_s": 1000, "party": [{"name": "Nab", "template": "t1", "level": 3},
              {"name": "Gale", "template": "t2", "level": 3}],
              "quests": {"Q1": {"category": "Active", "steps": ["a"]}},
              "inventory": {"Nab": ["Potion"]},
              "ecs": {"approval": [{"companion": "Gale",
                                    "towards": {"Nab": 10, "Riccardo": 5}}]}}  # fmt: skip
    items = ["Potion"] + [f"Item{i}" for i in range(10)]
    after = {"game_time_s": 2000, "game_day": 4,
             "party": [{"name": "Nab", "template": "t1", "level": 4},
                       {"name": "Karlach", "template": "t3", "level": 4}],
             "quests": {"Q1": {"category": "CompletedQuests", "steps": ["a"]},
                        "Q2": {"category": "Active", "steps": []}},
             "quest_titles": {"Q2": "Rescue the Grand Duke"},
             "inventory": {"Nab": items},
             "ecs": {"approval": [{"companion": "Gale", "towards": {"Nab": 15, "Riccardo": 5}}],
                     "dead_globals": [{"name": "Gnoll", "internal": "S_Gnoll"},
                                      {"name": None, "internal": None}]}}  # fmt: skip
    for sid, state in (("s03", before), ("s04", after)):
        (store.snapshots.path(sid) / "state.json").write_text(json.dumps(state), "utf-8")
    texts = {
        "schema_version": STATE_TEXT_SCHEMA_VERSION,
        "items": {"Item0": "Longsword"},
        "quests": {"Q1": {"title": "Find the Druid"}},
    }
    (store.snapshots.path("s04") / "state_text.json").write_text(json.dumps(texts), "utf-8")
    (store.snapshots.path("s03") / "state_text.json").write_text('{"schema_version": 99}', "utf-8")


def test_instant(tmp_path: Path) -> None:
    from bg3chronicles.write import drafts

    store, sid = recorded(tmp_path)
    _states(store)
    T.transcribe_session(store, sid, FakeTranscriber(), Options(model="small"))
    merged = T.read_merged(store, sid)
    assert merged is not None
    first = merged["lines"][0]["id"]
    run = drafts.next_run(store, sid)
    material = drafts.write_material(store, sid, run, {"lines": [first], "facts": [{"id": "F01"}]})
    text = f"# Cronaca\n\n## Inizio\n\n- Nab parla per primo [{first}, F01]\n- Non citato\n"
    drafts.add(store, sid, "cronaca", text, run=run, material=material)

    d = atlas.instant(store, sid, 5.0)
    assert d["session_id"] == sid and d["t"] == 5.0 and d["at"] == "2026-12-03T21:25:12.542Z"
    assert d["has_recording"] and d["cronaca"] == "cronaca.v001.md"
    # the nearest snapshot is the one of 21:30, the one before it is the last session's
    assert d["snapshot"] == {
        "snapshot_id": "s04", "at": "2026-12-03T21:30:07.542Z", "t": 300.0,
        "label": "Sessione 04", "game_day": 4, "game_time_s": 2000}  # fmt: skip
    assert d["previous"]["snapshot_id"] == "s03" and d["previous"]["t"] < 0
    c = d["changes"]
    assert c["quests_new"] == ["Rescue the Grand Duke"] and c["quests_completed"] == [
        "Find the Druid"
    ]
    assert c["level_ups"] == [{"name": "Nab", "level": 4}]
    assert (c["joined"], c["left"], c["deaths"]) == (["Karlach"], ["Gale"], ["Gnoll"])
    assert c["items"][0] == {"name": "Longsword", "count": 1}
    assert len(c["items"]) == atlas.INSTANT_ITEMS and c["items_more"] == 2
    assert c["approval"] == [{"companion": "Gale", "towards": "Nab", "delta": 5}]
    assert c["summary"]["level_ups"] == 1 and c["summary"]["deaths"] == 2
    # a minute of transcript either side, each line with the claims of the cronaca citing it
    assert d["speech"] and all(-55 <= line["t"] <= 65 for line in d["speech"])
    line = d["speech"][0]
    assert line["id"] == first and line["start_s"] == 0.0 and line["username"] is not None
    assert line["cited"] == [{"line": 5, "section": "Inizio", "text": "Nab parla per primo [" +
                              first + ", F01]"}]  # fmt: skip
    assert all(not x["cited"] for x in d["speech"][1:])
    # the events within five minutes: what the save brought, at 300 s
    kinds = {e["kind"] for e in d["events"]}
    assert {"quest.new", "quest.done", "level.up"} <= kinds
    assert {e["t"] for e in atlas.instant(store, sid, 400.0)["events"]} == {300.0}
    assert atlas.instant(store, sid, 1000.0)["events"] == []


def test_instant_without_material(tmp_path: Path) -> None:
    from bg3chronicles.write import drafts

    store, sid = recorded(tmp_path)  # transcript not yet made: no speech
    _states(store)
    drafts.add(store, sid, "cronaca", "# Cronaca", run=1, material="material.v001.json")
    (store.snapshots.path("s03") / "state.json").unlink()
    d = atlas.instant(store, sid, -595000.0)  # nearer the first snapshot: nothing before it
    assert d["snapshot"]["snapshot_id"] == "s03" and d["previous"] is None
    assert d["changes"] is None and d["cronaca"] == "cronaca.v001.md" and d["speech"] == []
    d = atlas.instant(store, sid, 300.0)  # the state before is missing: no changes
    assert d["previous"]["snapshot_id"] == "s03" and d["changes"] is None


def test_instant_without_snapshots(tmp_path: Path) -> None:
    store = SessionStore.open(SnapshotStore.open(tmp_path / "campaign"))
    sid = store.create(number=1, played_on="2026-11-19")["session_id"]
    d = atlas.instant(store, sid, 60.0)
    assert d["snapshot"] is None and d["previous"] is None and d["changes"] is None
    assert d["speech"] == [] and d["events"] == [] and not d["has_recording"]
    assert d["cronaca"] is None


def test_instant_api(logged: tuple[SessionStore, str], tmp_path: Path) -> None:
    store, sid = logged
    c, _ = make(tmp_path / "app", campaign=store.snapshots)
    r = c.get(f"/api/events/sessions/{sid}/instant", params={"t": 65}, headers=AUTH)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["snapshot"]["snapshot_id"] == "a" and d["previous"] is None
    # the log's events within five minutes, the dialog of 10-40 s among them
    assert {e["kind"] for e in d["events"]} >= {"dialog", "rest.short"}
    r = c.get(f"/api/events/sessions/{sid}/instant", params={"t": 1000}, headers=AUTH)
    assert r.json()["snapshot"]["snapshot_id"] == "b"
    assert r.json()["previous"]["snapshot_id"] == "a" and r.json()["changes"] is not None
    r = c.get("/api/events/sessions/nope/instant", params={"t": 0}, headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "session_not_found"
    assert c.get(f"/api/events/sessions/{sid}/instant", headers=AUTH).status_code == 422
