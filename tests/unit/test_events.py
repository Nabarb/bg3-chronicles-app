"""The campaign's events index (M3-09): events from the diffs, the dialog rolls and the Chronicle
logs, fused; salience, sessions, the cache and the key; API and CLI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles import events as E
from bg3chronicles.campaign import config as cc
from bg3chronicles.sessions import SessionStore
from bg3chronicles.sessions import chronicle as C
from bg3chronicles.snapshots import SnapshotStore
from tests.unit.test_api import AUTH, make
from tests.unit.test_chronicle import ANNIE, ANNIE_GAME, SHART, rec, who, write_sitting
from tests.unit.test_sessions import add_snapshot

GOBLIN = who("ffff0000-0000-0000-0000-000000000001", "Goblin", None)
GALE = "ad9af97d-75da-406a-ae13-7071c563f604"


def member(template: str, name: str, level: int) -> dict[str, Any]:
    return {"template": template, "name": name, "level": level}


def state(game_time: int, quests: dict[str, Any], party: list[dict[str, Any]],
          approval: int, days: int, **extra: Any) -> dict[str, Any]:  # fmt: skip
    return {
        "game_time_s": game_time, "quests": quests,
        "ecs": {"party": party, "days_passed": days, "dead_globals": extra.pop("dead", []),
                "approval": [{"companion": "Shadowheart", "towards": {"Annie": approval}}]},
        **extra,
    }  # fmt: skip


STATES = {
    "s03": state(20, {"Q1": {"steps": ["a"]}, "Q3": {"steps": ["a"]}, "Q4": {"steps": ["a"]}},
                 [member(ANNIE, "Annie", 5), member(SHART, "Shadowheart", 5)], 10, 3),
    "s04": state(30, {"Q1": {"steps": ["a", "b"]}, "Q2": {"steps": ["x"]},
                      "Q3": {"steps": ["a"], "category": "CompletedQuests"},
                      "Q4": {"steps": ["a"]}},
                 [member(ANNIE, "Annie", 6), member(SHART, "Shadowheart", 5),
                  member(GALE, "Gale", 5)], 22, 4,
                 dead=[{"name": "Kagha", "internal": "K"}, {"name": None, "internal": None}],
                 dialogs=[
                     {"file": "D1", "t": 25, "day": 2, "speaker": "Zevlor",
                      "rolls": [{"who": "Annie", "skill": "Persuasion", "success": True}]},
                     {"file": "D2", "t": None, "rolls": [{"who": "Annie", "skill": None,
                                                          "ability": "STR", "success": False}]},
                     {"file": "D3", "t": 1, "rolls": [{"who": "Annie", "skill": "Insight"}]},
                 ],
                 quest_titles={"Q2": "The Second Quest"}),
    "s05": state(40, {"Q1": {"steps": ["a", "b"]}, "Q2": {"steps": ["x"]},
                      "Q3": {"steps": ["a"], "category": "CompletedQuests"},
                      "Q4": {"steps": ["a", "end"], "category": "CompletedQuests"}},
                 [member(ANNIE, "Annie", 6), member(SHART, "Shadowheart", 5)], 22, 4,
                 quest_titles={"Q2": "La seconda missione", "Q4": "Fourth"}),
}  # fmt: skip

EVENING = [
    rec(0, "2026-12-03 21:28:48.9770000", "session_start", version="0.2.0"),
    rec(1, "2026-12-03 21:30:00.0000000", "combat_start", combat="c1"),
    rec(2, "2026-12-03 21:30:05.0000000", "round", combat="c1", round=1),
    rec(3, "2026-12-03 21:30:06.0000000", "round", combat="c1", round=2),
    rec(4, "2026-12-03 21:30:14.0000000", "kill", by=who(ANNIE_GAME, "Annie"), target=GOBLIN),
    rec(5, "2026-12-03 21:30:15.0000000", "status", status="DOWNED",
        who=who(SHART, "Shadowheart")),
    rec(6, "2026-12-03 21:30:20.0000000", "combat_end", combat="c1"),
    rec(7, "2026-12-03 21:31:00.0000000", "resurrected", who=who(SHART, "Shadowheart")),
    rec(8, "2026-12-03 21:32:00.0000000", "level_up", who=who(ANNIE_GAME, "Annie")),
    rec(9, "2026-12-03 21:32:01.0000000", "level_up", who=GOBLIN),
    rec(10, "2026-12-03 21:32:30.0000000", "level_up", who=who(ANNIE_GAME, "Annie")),
    rec(11, "2026-12-03 21:33:00.0000000", "approval", companion=who(SHART, "Shadowheart"),
        toward=who(ANNIE_GAME, "Annie"), value=20),
    rec(12, "2026-12-03 21:33:30.0000000", "approval", companion=who(SHART, "Shadowheart"),
        toward=who(ANNIE_GAME, "Annie"), value=22),
    rec(13, "2026-12-03 21:35:00.0000000", "crime", crime="Theft", victim=GOBLIN,
        criminals=[who(ANNIE_GAME, "Annie")]),
    rec(14, "2026-12-03 21:40:00.0000000", "quest", quest="Q2", step="x",
        who=who(ANNIE_GAME, "Annie")),
    rec(15, "2026-12-03 21:41:00.0000000", "quest", quest="Q1", step="b"),
    rec(16, "2026-12-03 21:42:00.0000000", "long_rest"),
    rec(17, "2026-12-03 21:43:00.0000000", "level", level="WLD_Main_A"),
    rec(18, "2026-12-03 21:50:00.0000000", "died", who=who(SHART, "Shadowheart")),
    rec(19, "2026-12-03 22:00:00.0000000", "kill", by=GOBLIN, target=who(SHART, "Shadowheart")),
    rec(20, "2026-12-03 22:01:00.0000000", "combat_start", combat="c2"),
    rec(21, "2026-12-03 22:02:00.0000000", "status", status="DOWNED",
        who=who(ANNIE_GAME, "Annie")),
    rec(22, "2026-12-03 23:58:00.5000000", "game_state", to="Save"),
]  # fmt: skip

RESPEC = [
    rec(0, "2026-12-10 21:08:35.7000000", "session_start", version="0.2.0"),
    *[rec(i, f"2026-12-10 21:11:2{i}.0000000", "level_up", who=who(ANNIE_GAME, "Annie"))
      for i in range(1, 4)],
    rec(4, "2026-12-10 22:00:00.0000000", "quest", quest="Q4", step="end"),
    rec(5, "2026-12-10 22:30:00.0000000", "approval", companion=who(SHART, "Shadowheart"),
        toward=who(ANNIE_GAME, "Annie"), value=12),
    rec(6, "2026-12-10 23:49:00.0000000", "game_state", to="Save"),
]  # fmt: skip


@pytest.fixture
def store(tmp_path: Path) -> SessionStore:
    snaps = SnapshotStore.open(tmp_path / "campaign")
    for sid, when in (("s03", "2026-11-27T22:41:00Z"), ("s04", "2026-12-03T23:58:03Z"),
                      ("s05", "2026-12-10T23:49:28Z")):  # fmt: skip
        add_snapshot(snaps, sid, when, game_time=STATES[sid]["game_time_s"])
        (snaps.dir / sid / "state.json").write_text(json.dumps(STATES[sid]), "utf-8")
    people = [cc.Character(ANNIE, "Annie", "player", "Calcalaida"),
              cc.Character(SHART, "Shadowheart", "companion")]  # fmt: skip
    cc.save(cc.CampaignConfig(name="Onore", players=[cc.Player("Calcalaida", "calc")],
                              characters=people), snaps.root)  # fmt: skip
    store = SessionStore.open(snaps)
    root = tmp_path / "chronicle"
    write_sitting(root, "20261203212848", EVENING)
    write_sitting(root, "20261210210835", RESPEC)
    cfg = cc.load(snaps.root)
    for number, day, log in ((4, "2026-12-03", "20261203212848"),
                             (5, "2026-12-10", "20261210210835")):  # fmt: skip
        sid = store.create(number=number, played_on=day)["session_id"]
        C.import_logs(store, sid, root, [log], cfg)
    return store


def by_kind(events: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for ev in events:
        out.setdefault(ev["kind"], []).append(ev)
    return out


def test_index(store: SessionStore) -> None:
    evs = E.index(store)
    k = by_kind(evs)
    assert [e["at"] for e in evs] == sorted(e["at"] for e in evs)
    assert all(e["salience"] >= 2 for e in evs)
    s1, s2 = (s["session_id"] for s in store.sessions())
    # fused: the diff's id and window, the log's time
    (new,) = k["quest.new"]
    assert new["id"].startswith("diff:") and new["at"] == "2026-12-03T21:40:00.000Z"
    assert new["time_quality"] == "exact" and "at_from" not in new
    assert [list(s) for s in new["sources"]] == [["diff", "section"], ["log", "n", "session"]]
    assert new["session_id"] == s1 and new["salience"] == 3
    steps = {(e["data"]["quest"], e["data"]["step"]): e for e in k["quest.step"]}
    assert steps["Q1", "b"]["at"] == "2026-12-03T21:41:00.000Z"
    assert steps["Q4", "end"]["id"].startswith("diff:") and steps["Q4", "end"]["session_id"] == s2
    done = {e["data"]["quest"]: e for e in k["quest.done"]}
    assert done["Q3"]["time_quality"] == "window"  # no step in the log: the window
    assert done["Q3"]["at_from"] == "2026-11-27T22:41:00.000Z"
    assert done["Q3"]["at"] == "2026-12-03T23:58:03.000Z"
    assert done["Q4"]["at"] == "2026-12-10T22:00:00.000Z"  # the time of its last step
    # level-ups: the log burst fused with the diff; the respec of 10 December left out
    (level,) = k["level.up"]
    assert level["data"] == {"before": 5, "after": 6} and level["at"] == "2026-12-03T21:32:00.000Z"
    assert level["actors"] == [{"name": "Annie", "template": ANNIE, "character": "Annie",
                                "player": "Calcalaida"}]  # fmt: skip
    # approval: the log's totals become changes; the fused one keeps the diff's numbers
    (appr, later) = k["approval"]
    assert appr["data"]["delta"] == 12 and appr["at"] == "2026-12-03T21:33:30.000Z"
    assert later["data"] == {"companion": "Shadowheart", "towards": "Annie", "after": 12,
                             "before": 22, "delta": -10}  # fmt: skip
    assert later["id"].startswith("log:") and later["session_id"] == s2
    # from the log only
    (combat, other) = k["combat"]
    assert combat["data"] == {"combat": "c1", "end": "2026-12-03T21:30:20.000Z", "rounds": 2,
                              "kills": 1, "downed": 1}  # fmt: skip
    assert other["data"]["end"] is None and other["data"]["downed"] == 1
    assert [e["actors"][0]["name"] for e in k["kill"]] == ["Annie"]
    assert k["kill"][0]["actors"][1] == {"name": "Goblin"}
    assert len(k["downed"]) == 2 and len(k["resurrect"]) == 1
    deaths = {e["actors"][0]["name"]: e for e in k["death"]}
    assert deaths["Shadowheart"]["salience"] == 3 and deaths["Kagha"]["salience"] == 2
    assert deaths["Kagha"]["time_quality"] == "window"
    assert k["crime"][0]["data"] == {"crime": "Theft"}
    assert [e["time_quality"] for e in k["rest.long"]] == ["exact"]  # the diff's is dropped
    assert k["area"][0]["data"] == {"area": "WLD_Main_A"}
    assert [e["actors"] for e in k["party.join"]] == [[{"name": "Gale"}]]
    assert [e["actors"] for e in k["party.leave"]] == [[{"name": "Gale"}]]
    # rolls: estimated from game time, a window when it cannot be
    rolls = {e["data"]["dialog"]: e for e in k["roll"]}
    assert rolls["D1"]["at"] == "2026-12-03T23:57:58.000Z"
    assert rolls["D1"]["time_quality"] == "estimated" and rolls["D1"]["game_time_s"] == 25
    assert rolls["D1"]["game_day"] == 2 and rolls["D1"]["data"]["speaker"] == "Zevlor"
    assert rolls["D2"]["time_quality"] == "window" and rolls["D2"]["data"]["ability"] == "STR"
    assert rolls["D3"]["time_quality"] == "estimated"
    assert set(k) <= set(E.KINDS)


def test_cache_key_and_rebuild(store: SessionStore, monkeypatch: pytest.MonkeyPatch) -> None:
    first = E.index(store)
    root = store.root / E.DIR
    meta = json.loads((root / E.META).read_text("utf-8"))
    assert meta["schema_version"] == 2 and meta["counts"]["quest.done"] == 2
    assert sorted(p.name for p in (root / E.DIFFS).iterdir()) == ["s03__s04.json",
                                                                  "s04__s05.json"]  # fmt: skip
    calls: list[str] = []
    real = E._pair
    monkeypatch.setattr(
        E, "_pair", lambda st, a, b: calls.append(b["snapshot_id"]) or real(st, a, b)
    )
    assert E.index(store) == first and calls == []  # unchanged: read back
    add_snapshot(store.snapshots, "s06", "2026-12-17T23:00:00Z", game_time=50)
    (store.snapshots.dir / "s06" / "state.json").write_text(json.dumps(STATES["s05"]), "utf-8")
    E.index(store)
    assert calls == ["s06"]  # only the new pair
    again = E.rebuild(store)
    assert [e["id"] for e in again] == [e["id"] for e in E.index(store)]
    assert sorted(calls) == ["s04", "s05", "s06", "s06"]
    # campaign.toml changes the players: rebuilt without computing any diff
    (store.root / cc.FILENAME).write_text("broken = [", "utf-8")
    calls.clear()
    plain = by_kind(E.index(store))["level.up"][0]["actors"][0]
    assert calls == [] and "player" not in plain


def test_query_and_titles(store: SessionStore) -> None:
    evs = E.index(store)
    assert {e["kind"] for e in E.query(evs, min_salience=3)} == {
        "quest.new",
        "quest.done",
        "level.up",
        "resurrect",
        "death",
    }
    assert {e["session_id"] for e in E.query(evs, session="2026-12-10_s05")} == {"2026-12-10_s05"}
    assert [e["kind"] for e in E.query(evs, kinds=["combat"])] == ["combat", "combat"]
    window = E.query(evs, start="2026-12-03T21:30:00Z", end="2026-12-03T21:30:20Z")
    assert [e["kind"] for e in window] == ["combat", "kill", "downed"]
    assert E.query(evs, start="2027-01-01T00:00:00Z") == []
    assert E.quest_titles(store) == {"Q2": "La seconda missione", "Q4": "Fourth"}


def test_undone_by_a_reload(tmp_path: Path) -> None:
    """The table closes the game after a lost fight and reloads: the fight is lived again."""
    store = SessionStore.open(SnapshotStore.open(tmp_path / "campaign"))
    boss = who("eeee0000-0000-0000-0000-000000000001", "Inquisitor", None)
    root = tmp_path / "chronicle"
    write_sitting(
        root,
        "20261203210000",
        [
            rec(0, "2026-12-03 21:00:00.0000000", "session_start", version="0.2.0"),
            rec(1, "2026-12-03 21:10:00.0000000", "game_state", to="Save"),
            rec(2, "2026-12-03 21:20:00.0000000", "game_state", to="Save"),
            rec(
                3,
                "2026-12-03 21:25:00.0000000",
                "approval",
                companion=who(SHART, "Shadowheart"),
                toward=who(ANNIE_GAME, "Annie"),
                value=30,
            ),
            rec(4, "2026-12-03 21:30:00.0000000", "quest", quest="Q9", step="Fight"),
            rec(5, "2026-12-03 21:35:00.0000000", "died", who=who(SHART, "Shadowheart")),
            rec(6, "2026-12-03 21:36:00.0000000", "game_state", to="Save"),  # quitting saves too
        ],
    )
    write_sitting(
        root,
        "20261203214000",
        [  # no save before the repeat: undone from its start
            rec(0, "2026-12-03 21:40:00.0000000", "session_start", version="0.2.0"),
            rec(1, "2026-12-03 21:45:00.0000000", "died", who=boss),
        ],
    )
    write_sitting(root, "20261203220000", [
        rec(0, "2026-12-03 22:00:00.0000000", "session_start", version="0.2.0"),
        rec(1, "2026-12-03 22:05:00.0000000", "quest", quest="Q9", step="Fight"),
        rec(2, "2026-12-03 22:06:00.0000000", "approval", companion=who(SHART, "Shadowheart"),
            toward=who(ANNIE_GAME, "Annie"), value=12),
        rec(3, "2026-12-03 22:07:00.0000000", "approval", companion=who(SHART, "Shadowheart"),
            toward=who(ANNIE_GAME, "Annie"), value=20),
        rec(4, "2026-12-03 22:10:00.0000000", "died", who=boss),
        rec(5, "2026-12-03 22:20:00.0000000", "game_state", to="Save"),
    ])  # fmt: skip
    sid = store.create(number=1, played_on="2026-12-03")["session_id"]
    C.import_logs(store, sid, root)
    assert E.undone_from(C.events(store, sid)) == {
        "20261203210000": "2026-12-03T21:20:00.000Z",
        "20261203214000": "2026-12-03T21:40:00.000Z",
    }
    evs = E.index(store)
    steps = [(e["at"][11:16], e.get("undone", False)) for e in evs if e["kind"] == "quest.step"]
    assert steps == [("21:30", True), ("22:05", False)]
    assert [e.get("undone", False) for e in evs if e["kind"] == "death"] == [True]
    # the change after the reload counts from the last total of the kept story: none here
    (appr,) = [e for e in evs if e["kind"] == "approval"]
    assert appr["data"]["before"] == 12 and appr["data"]["delta"] == 8 and "undone" not in appr


def test_every_kind_has_its_message() -> None:
    from bg3chronicles.i18n import t

    for lang in ("en", "it"):
        for kind in E.KINDS:
            key = "cli_event_" + kind.replace(".", "_")
            assert t(key, lang) != key, (lang, kind)


def test_empty_campaign(tmp_path: Path) -> None:
    store = SessionStore.open(SnapshotStore.open(tmp_path / "campaign"))
    assert E.index(store) == [] and E.quest_titles(store) == {}
    assert E.rebuild(store) == []


# ----------------------------------------------------------------------------- API and CLI


def test_api(store: SessionStore, tmp_path: Path) -> None:
    c, _ = make(tmp_path, campaign=store.snapshots)
    r = c.get("/c/events", params={"min_salience": 3, "kind": ["quest.new", "quest.done"]},
              headers=AUTH)  # fmt: skip
    body = r.json()
    assert r.status_code == 200 and len(body["events"]) == 3
    assert body["quest_titles"] == {"Q2": "La seconda missione", "Q4": "Fourth"}
    r = c.get("/c/events", params={"session": "2026-12-03_s04", "from": "2026-12-03T21:30:00",
                                     "to": "2026-12-03T21:31:00+00:00"}, headers=AUTH)  # fmt: skip
    assert [e["kind"] for e in r.json()["events"]] == ["combat", "kill", "downed", "resurrect"]
    assert c.get("/c/events", params={"min_salience": 4}, headers=AUTH).status_code == 422
    r = c.post("/c/events/rebuild", headers=AUTH)
    assert r.status_code == 200 and len(r.json()["events"]) > 20


@pytest.mark.usefixtures("saves")
def test_cli(store: SessionStore) -> None:
    from tests.unit.test_cli import run

    run("setup", "--ui-language", "en")
    camp = str(store.root)
    code, out, _ = run("events", "list", "--campaign", camp, "--min-salience", "3")
    rows = out.splitlines()
    assert code == 0 and rows[0].startswith("~ estimated time")
    assert rows[0].endswith("(undone) the game was reloaded from an earlier save")
    assert any(r.endswith("3  Annie levels up 5 → 6") for r in rows)
    assert any(r.endswith("3  New quest: La seconda missione") for r in rows)
    assert any("… 2026-12-03_s04  3  Quest completed: Q3" in r for r in rows)
    code, out, _ = run("events", "list", "--campaign", camp, "--kind", "roll", "--kind",
                       "approval", "--kind", "combat", "--kind", "kill", "--kind", "crime",
                       "--kind", "area", "--kind", "party.join", "--kind", "rest.long",
                       "--from", "2026-12-01T00:00", "--to", "2026-12-31T00:00")  # fmt: skip
    text = out.splitlines()[1:]
    assert any(r.endswith("Annie: Persuasion roll passed") for r in text)
    assert any(r.endswith("Annie: STR roll failed") for r in text)
    assert any(r.endswith("Shadowheart towards Annie: 10 → 22") for r in text)
    assert any(r.endswith("Combat: 2 rounds, 1 kills, 1 down") for r in text)
    assert any(r.endswith("Annie kills Goblin") for r in text)
    assert any(r.endswith("Crime Theft: Annie, Goblin") for r in text)
    assert any(r.endswith("Area: WLD_Main_A") for r in text)
    assert any(r.endswith("Gale joins the party") for r in text)
    assert any(r.endswith("Long rest ") for r in text)
    code, out, _ = run("events", "list", "--campaign", camp, "--session", "nope")
    assert code == 0 and out == "No events.\n"
    code, out, _ = run("events", "rebuild", "--campaign", camp)
    assert code == 0 and out.startswith("Events index rebuilt: ")


from tests.unit.test_cli import saves as saves  # noqa: E402  the fixture
