from bg3chronicles.save.legacy_diff import legacy_diff


def _state(**kw: object) -> dict[str, object]:
    base: dict[str, object] = {"flags_true": [], "quests": {}, "waypoints": [], "inventory": {}}
    base.update(kw)
    return base


def test_legacy_diff_sections() -> None:
    prev = _state(
        flags_true=["A", "B"],
        quests={"Q1": {"category": "Active", "steps": ["s1"]}},
        waypoints=["W1"],
        inventory={"Bard": ["Lute", "Potion"]},
    )
    cur = _state(
        flags_true=["B", "C"],
        quests={
            "Q1": {"category": "CompletedQuests", "steps": ["s1", "s2"]},
            "Q2": {"category": "Active", "steps": ["a"]},
        },
        waypoints=["W1", "W2"],
        inventory={"Bard": ["Lute", "Potion", "Potion"], "Sorcerer": ["Staff"]},
    )
    d = legacy_diff(prev, cur)
    assert d == {
        "schema_version": 1,
        "flags_new": ["C"],
        "flags_cleared": ["A"],
        "quests_new": ["Q2"],
        "quest_steps_new": {"Q1": ["s2"], "Q2": ["a"]},
        "quests_completed": ["Q1"],
        "waypoints_new": ["W2"],
        "items_new": {"Bard": ["Potion"], "Sorcerer": ["Staff"]},
    }
