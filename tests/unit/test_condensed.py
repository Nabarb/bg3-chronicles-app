"""The condensed log (M4-16): short rows that lead back to the lines of the log, and the deaths
that the log saw."""

from __future__ import annotations

import datetime

import pytest

from bg3chronicles.sessions import condensed
from tests.unit.test_combats import ANNIE, ESTHER, GHOUL, GHOUL2, NAB, SHADOW, enter, log


def texts(rows: list[condensed.Row]) -> list[str]:
    return [r["text"] for r in rows]


@pytest.mark.parametrize(
    ("spell", "words"),
    [
        ("Projectile_MAG_MelfsMagicArrow_3", "Melfs Magic Arrow"),
        ("Projectile_Fireball", "Fireball"),
        ("Target_MainHandAttack", "attack"),
        ("Target_OffhandAttack", "off-hand attack"),
        ("Throw_Throw", "throw"),
        ("Throw_FrenziedThrow", "frenzied throw"),
        (None, "?"),
    ],
)
def test_spell_names(spell: str | None, words: str) -> None:
    assert condensed.spell_name(spell) == words


def test_dialog_names() -> None:
    guid = "_01234567-89ab-cdef-0123-456789abcdef"
    assert condensed.dialog_file("CAMP_Halsin" + guid) == "CAMP_Halsin"
    assert condensed.dialog_file(None) == ""
    assert condensed.scene("CRE_Lance_Disarm" + guid) == "Lance Disarm"


FIGHT = log(
    *enter("21:00:00", "a", NAB, ANNIE, GHOUL, GHOUL2),
    ("21:00:00", "combat_start", {"combat": "a"}),
    ("21:00:01", "round", {"combat": "a", "round": 1}),
    ("21:00:05", "spell", {"by": ANNIE, "spell": "Projectile_Fireball", "action": 1}),
    ("21:00:06", "hit", {"by": ANNIE, "target": GHOUL, "dmg": 30, "action": 1}),
    ("21:00:06", "hit", {"by": ANNIE, "target": GHOUL, "dmg": 3, "action": 1}),
    ("21:00:06", "hit", {"by": ANNIE, "target": NAB, "dmg": 11, "action": 1}),
    ("21:00:06", "kill", {"by": ANNIE, "target": GHOUL, "action": 1}),
    ("21:00:10", "spell", {"by": NAB, "spell": "Throw_Throw", "target": GHOUL2, "action": 2}),
    ("21:00:11", "miss", {"by": NAB, "target": GHOUL2, "action": 2}),
    ("21:00:12", "spell", {"by": ANNIE, "spell": "Target_Hex", "target": GHOUL2, "action": 3}),
    ("21:00:12", "miss", {"by": ANNIE, "target": GHOUL2, "action": 3}),
    ("21:00:13", "spell", {"by": NAB, "spell": "Shout_Dash", "action": 4}),  # noise
    ("21:00:14", "spell", {"by": GHOUL2, "spell": "Target_Claws", "action": 5}),  # nothing came
    ("21:00:15", "spell", {"by": None, "spell": "Target_Claws"}),
    ("21:00:20", "hit", {"by": GHOUL2, "target": NAB, "dmg": 25, "action": 0}),
    ("21:00:20", "status", {"who": NAB, "status": "DOWNED"}),
    ("21:00:21", "round", {"combat": "a", "round": 2}),
    ("21:00:22", "spell", {"by": ANNIE, "spell": "Target_HealingWord", "target": NAB,
                           "action": 6}),
    ("21:00:23", "spell", {"by": ANNIE, "spell": "Target_HoldPerson", "target": GHOUL2,
                           "action": 7}),
    ("21:00:23", "status", {"who": GHOUL2, "status": "HOLD_PERSON", "by": ANNIE, "action": 7}),
    ("21:00:24", "status", {"who": NAB, "status": "FRIGHTENED"}),
    ("21:00:24", "status", {"who": NAB, "status": "BLESS"}),
    ("21:00:25", "reaction", {"who": NAB, "what": "Interrupt_AttackOfOpportunity"}),
    ("21:00:25", "reaction", {"who": NAB, "what": "Interrupt_Shield"}),
    ("21:00:26", "reaction", {"who": NAB, "what": "Interrupt_Shield"}),
    ("21:00:30", "hit", {"by": NAB, "target": GHOUL2, "dmg": 2, "action": 0}),  # too small to say
    ("21:00:35", "died", {"who": GHOUL2}),
    ("21:00:35", "kill", {"by": NAB, "target": GHOUL2}),
    ("21:00:36", "resurrected", {"who": GHOUL2}),
    ("21:00:37", "kill", {"by": NAB, "target": GHOUL2}),
    ("21:00:40", "combat_end", {"combat": "a"}),
)  # fmt: skip


def test_a_fight() -> None:
    start = next(e for e in FIGHT if e["kind"] == "combat_start")
    fights = {(start["log"], start["n"]): {"fact": "F01", "foes": ["Ghoul x2"]}}
    rows = condensed.rows(FIGHT, fights)
    assert [(r.get("round"), r["text"]) for r in rows] == [
        (None, "fight starts: Ghoul x2 [F01]"),
        (1, "Annie: Fireball -> Ghoul 33, Nab 11; kills Ghoul"),
        (1, "Nab: throw -> misses Ghoul"),
        (1, "Annie: Hex -> Ghoul, no damage"),
        (1, "Ghoul: hit -> Nab 25"),
        (1, "Nab goes down (Ghoul, 25)"),
        (2, "Annie: Healing Word -> Nab; Nab back up"),
        (2, "Annie: Hold Person -> Ghoul; Ghoul held"),
        (2, "Nab is frightened"),
        (2, "Nab reacts: Shield x2"),
        (2, "Ghoul dies (killed by Nab)"),
        (2, "Ghoul is brought back to life"),
        (2, "Nab kills Ghoul"),
        (2, "fight ends [F01]"),
    ]
    assert [r["id"] for r in rows[:2]] == ["E001", "E002"]
    # each row leads to its lines of the log
    by_line = {e["n"]: e for e in FIGHT}
    assert [by_line[n]["kind"] for n in rows[1]["lines"]] == ["spell", "hit", "hit", "hit", "kill"]
    assert all(r["at"] == by_line[r["lines"][0]]["at"] for r in rows)


def test_outside_the_fights() -> None:
    evs = log(
        ("21:00:00", "level", {}),
        ("21:01:00", "item", {"who": NAB, "item": "Key"}),
        ("21:01:10", "item", {"who": NAB, "item": "Potion"}),
        ("21:01:11", "item", {"who": NAB, "item": "Potion"}),  # already said
        ("21:01:12", "item", {"who": GHOUL, "item": "Bone"}),
        ("21:01:12", "gold", {"who": NAB, "delta": 40}),
        ("21:04:00", "gold", {"who": ANNIE, "delta": -25}),
        ("21:07:00", "gold", {"who": ANNIE, "delta": 3}),
        ("21:08:00", "quest", {"quest": "Q", "step": "s1"}),
        ("21:08:00", "quest", {"quest": "Q", "step": "s2"}),
        ("21:08:00", "quest", {"quest": "HIDDEN", "step": "x"}),
        ("21:09:00", "dialog_start", {"dialog": "A"}),
        ("21:09:05", "dialog_start", {"dialog": "B"}),  # no save knows it
        ("21:10:00", "approval", {"companion": SHADOW, "toward": NAB, "value": 12}),
        ("21:10:00", "approval", {"companion": ESTHER, "toward": NAB, "value": 3}),
        ("21:11:00", "roll", {"who": NAB, "result": 1, "criticality": 1}),
        ("21:11:01", "roll", {"who": NAB, "result": 0}),
        ("21:11:02", "roll", {"who": GHOUL, "result": 0}),
        ("21:12:00", "level_up", {"who": NAB}),
        ("21:12:30", "level_up", {"who": ANNIE}),
        ("21:13:00", "level_up", {"who": ANNIE}),
        ("21:13:00", "level_up", {"who": GHOUL}),
        ("21:14:00", "joined_party", {"who": SHADOW}),
        ("21:15:00", "left_party", {"who": SHADOW}),
        ("21:16:00", "crime", {"crime": "PickPocketFailed", "criminals": [NAB, GHOUL]}),
        ("21:16:00", "crime", {"crime": "Trespassing", "criminals": [NAB]}),
        ("21:20:00", "short_rest", {}),
        ("21:30:00", "long_rest", {}),
    )  # fmt: skip
    line = {e["kind"]: e["n"] for e in reversed(evs)}  # the first of each kind
    rows = condensed.rows(
        evs,
        quest=lambda q, step: None if q == "HIDDEN" else ("Find It", {"s1": "F01"}.get(step)),
        dialogs={(evs[0]["log"], line["dialog_start"]): "Volo [F02]"},
    )
    assert texts(rows) == [
        "the party enters another area",
        "Nab gets: Key, Potion; 40 gold gained",
        "Annie: 25 gold given",
        "quest: Find It [F01]",
        "dialog: Volo [F02]",
        "approval of Nab is now: Shadowheart 12, Lady Esther 3",
        "Nab passes a roll (critical)",
        "Nab fails a roll",
        "Nab levels up",
        "Annie is built again, level by level",
        "Shadowheart joins the party",
        "Shadowheart leaves the party",
        "crime: failed pickpocketing (Nab)",
        "short rest",
        "long rest",
    ]


def test_real_deaths_only() -> None:
    """The game writes "died" for the bodies of an area too, when the party enters it."""
    evs = log(
        ("21:00:00", "died", {"who": ESTHER}),  # a body
        ("21:01:00", "hit", {"by": NAB, "target": GHOUL, "dmg": 5}),
        ("21:01:01", "died", {"who": GHOUL}),
        ("21:01:01", "kill", {"by": NAB, "target": GHOUL}),  # the same death
        ("21:02:00", "died", {"who": NAB}),
    )
    assert [e["n"] for e in condensed.deaths(evs)] == [2, 4]
    assert texts(condensed.rows(evs)) == ["Ghoul dies (killed by Nab)", "Nab dies"]


def test_rows_that_fit() -> None:
    rows = [{"id": f"E00{i}", "at": str(i), "weight": w} for i, w in enumerate((1, 3, 2, 3))]
    assert [r["id"] for r in condensed.fit(rows, lambda r: 10, 30)] == ["E001", "E002", "E003"]
    assert condensed.fit(rows, lambda r: 10, 5) == []
    assert datetime.timedelta(seconds=3) == condensed.SAME
