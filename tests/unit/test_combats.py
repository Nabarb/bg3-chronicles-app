"""The fights of a session and its numbers (M4-06), and the facts the journal gets from them."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles import events
from bg3chronicles.sessions import chronicle as C
from bg3chronicles.sessions import combats
from bg3chronicles.write import journal, material
from tests.unit import test_journal as TJ
from tests.unit.test_chronicle import ANNIE_GAME, SHART, rec, who, write_sitting

ANNIE, SHADOW = who(ANNIE_GAME, "Annie"), who(SHART, "Shadowheart")
NAB = who("7c237c1b-0000-0000-0000-000000000001", "Nab")


def foe(n: int, name: str) -> dict[str, Any]:
    return who(f"ffff0000-0000-0000-0000-{n:012d}", name, None)


GHOUL, GHOUL2, ESTHER = foe(1, "Ghoul"), foe(2, "Ghoul"), foe(3, "Lady Esther")
PIKE = foe(9, "Returning Pike")  # on the ground, in the fight as everything around


def log(*lines: tuple[str, str, dict[str, Any]], name: str = "20261203210000",
        ) -> list[dict[str, Any]]:  # fmt: skip
    """Normalized events from (time, kind, fields)."""
    out = []
    for n, (clock, k, data) in enumerate(lines):
        e = C.normalize(rec(n, f"2026-12-03 {clock}", k, **data), name, ({}, {}))
        assert e is not None
        out.append(e)
    return out


def enter(at: str, combat: str, *people: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    return [(at, "enter_combat", {"who": p, "combat": combat}) for p in people]


SPLIT = log(
    *enter("21:00:00", "a", NAB, GHOUL, GHOUL2, PIKE),
    ("21:00:00", "combat_start", {"combat": "a"}),
    ("21:01:00", "round", {"combat": "a", "round": 1}),
    ("21:01:00", "turn", {"who": GHOUL2}),
    *enter("21:02:00", "b", ANNIE, ESTHER),
    ("21:02:00", "combat_start", {"combat": "b"}),
    ("21:02:01", "round", {"combat": "b", "round": 1}),
    ("21:03:00", "round", {"combat": "a", "round": 3}),
    # one swing, two damage types; then the same action again, a second later
    ("21:03:10.000", "hit", {"by": NAB, "target": GHOUL, "dmg": 20, "type": "Piercing",
                             "action": 7}),
    ("21:03:10.001", "hit", {"by": NAB, "target": GHOUL, "dmg": 9, "type": "Fire", "action": 7}),
    ("21:03:11.000", "hit", {"by": NAB, "target": GHOUL, "dmg": 5, "type": "Fire", "action": 7}),
    ("21:03:12", "hit", {"by": ANNIE, "target": ESTHER, "dmg": 27, "type": "Fire", "action": 8}),
    ("21:03:13", "hit", {"by": PIKE, "target": NAB, "dmg": 2, "action": 0}),
    ("21:03:14", "hit", {"by": ANNIE, "target": NAB, "dmg": 11, "type": "Fire", "action": 9}),
    ("21:03:15", "kill", {"by": ANNIE, "target": ESTHER}),
    ("21:03:16", "combat_end", {"combat": "b"}),
    ("21:03:20", "status", {"who": NAB, "status": "DOWNED"}),
    ("21:03:21", "status", {"who": GHOUL2, "status": "DOWNED"}),  # not the party's
    ("21:03:30", "dying", {"who": NAB}),  # about to die: not another down
    ("21:03:32", "died", {"who": NAB}),
    ("21:03:40", "kill", {"by": GHOUL2, "target": NAB}),
    ("21:04:00", "kill", {"by": ANNIE, "target": GHOUL}),
    ("21:04:01", "combat_end", {"combat": "a"}),
    ("21:04:02", "combat_end", {"combat": "z"}),  # started before the log
)  # fmt: skip


def test_two_fights_at_once() -> None:
    s = combats.summary(SPLIT)
    a, b = s["combats"]
    assert (a["rounds"], a["seconds"], b["rounds"], b["seconds"]) == (3, 241, 1, 76)
    assert a["foes"] == {"Ghoul": 2} and b["foes"] == {"Lady Esther": 1}  # no pike
    assert a["killers"] == {"Annie": 1} and a["kills"] == 1 and b["killers"] == {"Annie": 1}
    assert a["downed"] == a["died"] == ["Nab"] and b["downed"] == []
    assert a["dealt"] == {"Nab": 34} and b["dealt"] == {"Annie": 27}
    assert a["strongest"]["dmg"] == 29 and a["strongest"]["type"] == "Piercing"
    assert s["strongest"] == a["strongest"] and b["strongest"]["target"] == "Lady Esther"
    assert s["downed"] == s["died"] == {"Nab": 1} and s["most_downed"] == {"who": ["Nab"],
                                                                          "count": 1}  # fmt: skip
    assert s["friendly"] == {"Annie": 11} and s["dealt"] == {"Nab": 34, "Annie": 27}
    assert s["taken"] == {"Nab": 13} and s["kills"] == {"Annie": 2}
    assert s["mvp"] == {"who": "Annie", "share": 0.721, "kills": 2, "dealt": 27, "healed": 0}
    # the campaign's timeline splits them the same way
    one, two = [e["data"] for e in events.from_log(SPLIT, "s") if e["kind"] == "combat"]
    assert (one["rounds"], one["kills"], one["downed"]) == (3, 1, 1)
    assert (two["rounds"], two["kills"], two["downed"]) == (1, 1, 0)
    assert one["end"] and two["end"]


def test_edges() -> None:
    empty = combats.summary([])
    assert empty["mvp"] is None and empty["strongest"] is None and empty["most_downed"] is None
    assert material.log_facts(empty, None) == []
    s = combats.summary(log(
        ("21:00:00", "hit", {"by": NAB, "target": GHOUL, "dmg": 0}),  # before any fight
        ("21:00:01", "combat_start", {"combat": "a"}),
        ("21:00:02", "status", {"who": NAB, "status": "DOWNED"}),
        ("21:00:03", "status", {"who": ANNIE, "status": "DOWNED"}),
        ("21:00:09", "miss", {"by": GHOUL, "target": None}),
    ))  # fmt: skip
    assert s["mvp"] is None and s["most_downed"] == {"who": ["Nab", "Annie"], "count": 1}
    assert s["combats"][0]["end"] is None and s["combats"][0]["seconds"] == 8
    # the game was closed mid-fight: what comes in the next sitting is not in it
    cut = log(("21:00:00", "combat_start", {"combat": "a"}))
    cut += log(("21:30:00", "kill", {"by": NAB, "target": GHOUL}), name="20261203213000")
    s = combats.summary(cut)
    assert s["combats"][0]["kills"] == 0 and s["kills"] == {"Nab": 1}
    assert s["mvp"]["share"] == 1.0


def test_healing_estimated_from_turns_and_hits() -> None:
    """A logger without ``hp`` lines: from the next reading after the spell."""
    word = {"by": SHADOW, "spell": "Target_HealingWord"}
    s = combats.summary(log(
        ("21:00:00", "combat_start", {"combat": "a"}),
        ("21:00:01", "turn", {"who": NAB, "hp": [10, 40]}),
        ("21:00:01", "turn", {"who": ANNIE, "hp": [30, 30]}),
        ("21:00:01", "turn", {"who": SHADOW, "hp": [5, 20]}),
        ("21:00:02", "spell", {**word, "target": NAB, "action": 1}),
        # a hit of two lines before the next turn: 14 left after 9, so there were 23
        ("21:00:10.000", "hit", {"by": GHOUL, "target": NAB, "dmg": 6, "hp": [14, 40],
                                 "action": 2}),
        ("21:00:10.001", "hit", {"by": GHOUL, "target": NAB, "dmg": 3, "hp": [14, 40],
                                 "action": 2}),
        ("21:00:20", "turn", {"who": NAB, "hp": [30, 40]}),  # a potion: nobody's
        ("21:01:00", "spell", {"by": SHADOW, "target": SHADOW, "spell": "Shout_HealingWord_Mass"}),
        ("21:01:10", "turn", {"who": SHADOW, "hp": [9, 20]}),
        ("21:01:10", "turn", {"who": ANNIE, "hp": [30, 30]}),  # nothing to heal
        ("21:01:20", "hit", {"by": GHOUL, "target": ANNIE, "dmg": 10, "hp": [20, 30]}),
        ("21:01:30", "turn", {"who": ANNIE, "hp": [25, 30]}),
        ("21:02:00", "spell", {"by": NAB, "target": NAB, "spell": "Shout_SecondWind"}),
        ("21:02:01", "turn", {"who": ANNIE, "hp": [28, 30]}),  # it heals only who casts it
        ("21:02:02", "short_rest", {"who": NAB}),
        ("21:02:03", "turn", {"who": NAB, "hp": [40, 40]}),
        ("21:03:00", "kill", {"by": NAB, "target": GHOUL}),
    ))  # fmt: skip
    assert s["healed"] == {"Shadowheart": 17} and s["combats"][0]["healed"] == s["healed"]
    # 17 of the 19 taken came back: nearly as heavy as the kills
    assert s["mvp"] == {"who": "Nab", "share": 0.528, "kills": 1, "dealt": 0, "healed": 0}
    facts = material.log_facts(s, None)
    assert facts[0]["healing"] == facts[1]["healing"] == {"Shadowheart": 17}
    assert "healing" not in facts[1]["mvp"]


def test_healing_from_hit_point_lines() -> None:
    """Logger 0.4.0: only the change within seconds of the spell, not what comes later."""
    lay = {"by": SHADOW, "target": NAB, "spell": "Target_CureWounds"}
    s = combats.summary(log(
        ("21:00:00", "hp", {"who": NAB, "hp": [10, 40]}),
        ("21:00:01", "hit", {"by": GHOUL, "target": NAB, "dmg": 5, "hp": [10, 40]}),
        ("21:00:02", "spell", lay),
        ("21:00:04", "hp", {"who": NAB, "hp": [22, 40]}),
        ("21:01:00", "spell", lay),  # interrupted
        ("21:02:00", "hp", {"who": NAB, "hp": [30, 40]}),  # a potion
    ))  # fmt: skip
    assert s["healed"] == {"Shadowheart": 12}
    assert s["mvp"]["who"] == "Shadowheart" and s["mvp"]["healed"] == 12
    assert material.log_facts(s, None) == []  # no fight


def replayed() -> list[dict[str, Any]]:
    """A fight lost, the game reloaded, the same fight won."""
    lost = log(
        ("21:00:00", "game_state", {"to": "Save"}),
        ("21:01:00", "combat_start", {"combat": "a"}),
        ("21:02:00", "hit", {"by": NAB, "target": GHOUL, "dmg": 50, "action": 1}),
        ("21:02:01", "kill", {"by": NAB, "target": GHOUL}),
        ("21:02:02", "died", {"who": GHOUL}),
        ("21:03:00", "status", {"who": ANNIE, "status": "DOWNED"}),
        ("21:04:00", "died", {"who": ANNIE}),
    )
    won = log(
        ("21:11:00", "combat_start", {"combat": "b"}),
        ("21:12:00", "hit", {"by": ANNIE, "target": GHOUL, "dmg": 30, "action": 1}),
        ("21:12:01", "kill", {"by": ANNIE, "target": GHOUL}),
        ("21:12:02", "died", {"who": GHOUL}),
        ("21:13:00", "combat_end", {"combat": "b"}),
        name="20261203211000",
    )
    return lost + won


def test_undone_fights_are_listed_not_counted() -> None:
    s = combats.summary(replayed())
    assert [f["undone"] for f in s["combats"]] == [True, False]
    assert s["combats"][0]["died"] == ["Annie"] and s["combats"][0]["dealt"] == {"Nab": 50}
    assert s["kills"] == {"Annie": 1} and s["dealt"] == {"Annie": 30}
    assert s["downed"] == s["died"] == {} and s["strongest"]["dmg"] == 30
    facts = material.log_facts(s, None)
    assert [f.get("reloaded") for f in facts] == [True, None, None]
    assert facts[0]["unfinished"] is True and "at" not in facts[0]


def test_facts() -> None:
    a, b, stats = material.log_facts(combats.summary(SPLIT), "2026-12-03T20:59:00Z")
    assert a == {
        "kind": "combat", "at": "0:01:00", "minutes": 4, "rounds": 3, "foes": ["Ghoul ×2"],  # noqa: RUF001
        "kills": {"Annie": 1}, "downs": ["Nab"], "deaths": ["Nab"], "damage": {"Nab": 34},
        "strongest_hit": {"who": "Nab", "target": "Ghoul", "damage": 29},
        "path": "log/20261203210000/4", "t": "2026-12-03T21:00:00.000Z",
    }  # fmt: skip
    assert b["foes"] == ["Lady Esther"] and "downs" not in b
    assert stats == {
        "kind": "session_stats", "mvp": {"who": "Annie", "kills": 2, "damage": 27},
        "most_downs": {"who": ["Nab"], "count": 1},
        "strongest_hit": {"who": "Nab", "target": "Ghoul", "damage": 29}, "kills": {"Annie": 2},
        "damage": {"Nab": 34, "Annie": 27}, "downs": {"Nab": 1}, "deaths": {"Nab": 1},
        "friendly_fire": {"Annie": 11}, "path": "log",
    }  # fmt: skip


@pytest.mark.parametrize(("lang", "section"), [("it", "## Combattimenti"), ("en", "## Combats")])
def test_journal(tmp_path: Path, lang: journal.Language, section: str) -> None:
    """The fights are among the facts and in the transcript, and the chronicle has their section;
    a session without a log has neither."""
    store, sid = TJ.session(tmp_path)
    plain = material.build(store, sid, None)
    assert section not in journal.render("cronaca", lang, plain, transcript="x").system
    start = store.get(sid)["recording"]["start_time"]
    day, clock = start[:10], start[11:16]
    root = tmp_path / "logs"
    name = day.replace("-", "") + "210000"
    write_sitting(root, name, [
        rec(0, f"{day} {clock}:30", "session_start", version="0.3.0"),
        rec(1, f"{day} {clock}:31", "combat_start", combat="a"),
        rec(2, f"{day} {clock}:32", "kill", by=NAB, target=GHOUL),
        rec(3, f"{day} {clock}:40", "combat_end", combat="a"),
    ])  # fmt: skip
    C.import_logs(store, sid, root, [name])
    m = material.build(store, sid, None)
    fight, stats = m.facts[-2:]
    assert (fight["kind"], stats["kind"]) == ("combat", "session_stats")
    assert m.facts[:-2] == plain.facts and next(iter(fight)) == "id"
    assert [e["offset_s"] for e in m.events] == sorted(e["offset_s"] for e in m.events)
    assert f"combat: Ghoul [{fight['id']}]" in m.transcript_text()
    sent = json.loads(m.facts_json())["facts"][-2]
    assert sent["foes"] == ["Ghoul"] and "path" not in sent and "t" not in sent
    p = journal.render("cronaca", lang, m, transcript=m.transcript_text())
    assert section in p.system and "reloaded" in p.system
