"""Semantic diff (M1-11): one synthetic pair per section, always consistent with the legacy
``diff.json``; on real consecutive saves (``BG3C_PRIVATE_SAVES``) the legacy files must be
reproduced exactly."""

from __future__ import annotations

import copy
import itertools
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles.diff import legacy_view, pointer, semantic_diff
from bg3chronicles.save.legacy_diff import legacy_diff

GOLDEN = Path(__file__).resolve().parents[1] / "fixtures" / "golden" / "synthetic-full"
State = dict[str, Any]


@pytest.fixture
def base() -> State:
    data: State = json.loads((GOLDEN / "state.json").read_text(encoding="utf-8"))
    return data


def resolve(state: State, path: str) -> Any:
    node: Any = state
    for part in path.split("/")[1:]:
        part = part.replace("~1", "/").replace("~0", "~")
        node = node[int(part)] if isinstance(node, list) else node[part]
    return node


def pair(base: State, change: Callable[[State], None]) -> tuple[State, State, dict[str, Any]]:
    after = copy.deepcopy(base)
    change(after)
    d = semantic_diff(base, after)
    # every entry points at something that exists on its side
    for section in ("flags", "inventory", "quests", "party", "waypoints"):
        for entries in d[section].values():
            for e in entries:
                resolve(after if e["in"] == "after" else base, e["path"])
    for e in d["approval"] + d["deaths"] + d["dialogs"]:
        resolve(after, e["path"])
    lv = legacy_view(d, after)
    assert lv == legacy_diff(base, after)
    return base, after, d


def test_identical_states_have_empty_diff(base: State) -> None:
    _, _, d = pair(base, lambda s: None)
    s = d["summary"]
    assert all(v in (0, None) for v in s.values()), s
    assert d["calendar"]["days_passed"]["delta"] == 0 and d["camp_supplies"]["delta"] == 0


def test_quests(base: State) -> None:
    def change(s: State) -> None:
        s["quests"]["SYN_Grove_Defend"]["steps"].append("Step_Won")
        s["quests"]["SYN_Grove_Defend"]["category"] = "CompletedQuests"
        s["quests"]["SYN_New"] = {
            "category": "Act1",
            "objective": None,
            "steps": ["S1"],
            "disabled": False,
        }
        s["quest_titles"]["SYN_New"] = "Nuova missione"

    _, _, d = pair(base, change)
    q = d["quests"]
    assert [(e["id"], e["title"]) for e in q["new"]] == [("SYN_New", "Nuova missione")]
    assert q["new"][0]["steps"][0]["id"] == "S1"
    assert [e["id"] for e in q["updated"]] == ["SYN_Grove_Defend"]
    assert q["updated"][0]["steps_new"] == [
        {"id": "Step_Won", "text": None, "path": "/quests/SYN_Grove_Defend/steps/2"}
    ]
    assert [e["path"] for e in q["completed"]] == ["/quests/SYN_Grove_Defend/category"]
    assert d["summary"]["quests_new"] == 1 and d["summary"]["quests_completed"] == 1


def test_quest_step_text_comes_from_state_text(base: State) -> None:
    after = copy.deepcopy(base)
    after["quests"]["SYN_Grove_Defend"]["steps"].append("Step_Won")
    text = {"quests": {"SYN_Grove_Defend": {"steps": [{"id": "Step_Won", "text": "Vinto."}]}}}
    d = semantic_diff(base, after, text)
    assert d["quests"]["updated"][0]["steps_new"][0]["text"] == "Vinto."


def test_flags(base: State) -> None:
    guid = "44444444-0000-4000-8000-0000000000aa"

    def change(s: State) -> None:
        s["flags_true"] = ["SYN_Visited_Grove", "SYN_New_Flag", guid]

    _, _, d = pair(base, change)
    assert [(e["flag"], e["resolved"]) for e in d["flags"]["added"]] == [
        (guid, False),
        ("SYN_New_Flag", True),
    ]
    assert [e["flag"] for e in d["flags"]["removed"]] == ["44444444-0000-4000-8000-000000000003"]
    assert d["flags"]["removed"][0]["in"] == "before"


def test_party_from_ecs(base: State) -> None:
    def change(s: State) -> None:
        tav = s["ecs"]["party"][0]
        tav["level"], tav["xp"], tav["hp"] = 5, 6500, [40, 46]
        tav["classes"][0]["level"] = 4
        s["ecs"]["party"].append({"template": "new-guy", "name": "Wyll", "level": 4})
        del s["ecs"]["party"][1]

    _, _, d = pair(base, change)
    changed = d["party"]["changed"][0]
    assert changed["name"] == "Tav il Grigio" and changed["path"] == "/ecs/party/0"
    assert changed["changes"]["level"] == {"before": 4, "after": 5}
    assert set(changed["changes"]) == {"level", "xp", "hp", "classes"}
    assert [m["name"] for m in d["party"]["joined"]] == ["Wyll"]
    assert len(d["party"]["left"]) == 1 and d["party"]["left"][0]["in"] == "before"
    assert d["summary"]["level_ups"] == 1


def test_party_without_ecs_uses_party_list(base: State) -> None:
    before = copy.deepcopy(base)
    before["ecs"] = {}
    after = copy.deepcopy(before)
    after["party"][0]["level"] = 5
    d = semantic_diff(before, after)
    assert d["party"]["changed"][0]["path"] == "/party/0"
    assert d["approval"] == [] and d["deaths"] == [] and d["camp_supplies"]["delta"] is None


def test_approval(base: State) -> None:
    def change(s: State) -> None:
        towards = s["ecs"]["approval"][0]["towards"]
        towards["Tav il Grigio"] = 30
        towards["Nuovo"] = 1

    _, _, d = pair(base, change)
    got = [(e["towards"], e["before"], e["after"], e["delta"]) for e in d["approval"]]
    assert got == [("Tav il Grigio", 25, 30, 5), ("Nuovo", None, 1, None)]
    assert d["approval"][0]["companion"] == "Karen"


def test_inventory(base: State) -> None:
    def change(s: State) -> None:
        s["inventory"]["Barbarian"] = ["WPN_Greataxe", "POT_Heal", "POT_Heal"]
        # legacy inventory_names: sorted on their own, NOT aligned with the ids
        s["inventory_names"]["Barbarian"] = ["Ascia bipenne", "Pozione", "Pozione"]
        s["inventory"]["Rogue"] = ["OBJ_Key"]
        s["inventory_names"]["Rogue"] = ["Chiave"]

    _, after, d = pair(base, change)
    added = [(e["owner"], e["item"], e["name"], e["count"]) for e in d["inventory"]["added"]]
    # without state_text there are no names: never guessed from inventory_names positions
    assert added == [("Barbarian", "POT_Heal", None, 2), ("Rogue", "OBJ_Key", None, 1)]
    removed = d["inventory"]["removed"]
    assert [(e["item"], e["name"], e["in"]) for e in removed] == [("ARM_Hide", None, "before")]
    assert d["summary"]["items_added"] == 3

    before_text = {"items": {"ARM_Hide": "Armatura di pelle"}}
    after_text = {"items": {"POT_Heal": "Pozione di guarigione", "OBJ_Key": "Chiave"}}
    d = semantic_diff(base, after, after_text, before_text)
    names = {e["item"]: e["name"] for e in d["inventory"]["added"] + d["inventory"]["removed"]}
    assert names == {
        "POT_Heal": "Pozione di guarigione",
        "OBJ_Key": "Chiave",
        "ARM_Hide": "Armatura di pelle",
    }


def test_deaths_calendar_supplies(base: State) -> None:
    def change(s: State) -> None:
        s["ecs"]["dead_globals"].append({"name": "Goblin", "internal": "S_Goblin"})
        s["ecs"]["days_passed"] = 5
        s["game_day"] = 5
        s["ecs"]["camp_supplies"] = 80

    _, _, d = pair(base, change)
    assert [e["name"] for e in d["deaths"]] == ["Goblin"]
    assert d["calendar"]["days_passed"]["delta"] == 2 and d["calendar"]["game_day"]["after"] == 5
    assert d["camp_supplies"] == {
        "before": 120,
        "after": 80,
        "delta": -40,
        "path": "/ecs/camp_supplies",
        "in": "after",
    }
    assert d["summary"]["deaths"] == 1 and d["summary"]["days_passed"] == 2


def test_dialogs_and_waypoints(base: State) -> None:
    def change(s: State) -> None:
        s["dialogs"].append(
            {
                "file": "SYN_New",
                "day": 4,
                "t": 12000,
                "speaker": "Druida",
                "place": "Grotta",
                "rolls": [
                    {"who": "Tav il Grigio", "skill": "Insight", "success": True},
                    {"who": "Tav il Grigio", "skill": "Stealth", "success": False},
                ],
            }
        )
        s["waypoints"].append("WAYP_New")

    _, _, d = pair(base, change)
    assert [(e["file"], e["speaker"], len(e["rolls"])) for e in d["dialogs"]] == [
        ("SYN_New", "Druida", 2)
    ]
    assert d["summary"]["rolls"] == 2 and d["summary"]["rolls_passed"] == 1
    assert [e["id"] for e in d["waypoints"]["new"]] == ["WAYP_New"]


def test_pointer_escapes() -> None:
    assert pointer("a/b", "c~d", 3) == "/a~1b/c~0d/3"


def test_states_without_optional_sections() -> None:
    d = semantic_diff({"quests": {}}, {"quests": {}})
    assert d["summary"]["days_passed"] is None and d["inventory"] == {"added": [], "removed": []}


# ----------------------------------------------------------------------------- real saves


def _real_pairs() -> list[tuple[Path, Path]]:
    root = os.environ.get("BG3C_PRIVATE_SAVES")
    if not root or not Path(root).is_dir():
        return []
    folders = sorted(p for p in Path(root).iterdir() if (p / "state.json").is_file())
    return [(a, b) for a, b in itertools.pairwise(folders) if (b / "diff.json").is_file()]


@pytest.mark.private
def test_real_consecutive_saves_match_legacy_diff() -> None:
    pairs = _real_pairs()
    if not pairs:
        pytest.skip("BG3C_PRIVATE_SAVES not set or no folder with a legacy diff.json")
    for a, b in pairs:
        before = json.loads((a / "state.json").read_text(encoding="utf-8"))
        after = json.loads((b / "state.json").read_text(encoding="utf-8"))
        expected = json.loads((b / "diff.json").read_text(encoding="utf-8"))
        got = legacy_view(semantic_diff(before, after), after)
        got.pop("schema_version")
        assert got == expected, (a.name, b.name)
