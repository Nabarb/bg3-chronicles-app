"""Synthetic tests for the LSMF reader and the ECS decoder (``save.ecs``)."""

from __future__ import annotations

import struct

import pytest

from bg3chronicles.formats.lsmf import LSMF, NONE
from bg3chronicles.save.ecs import World
from tests.synth.save import (
    E_DURGE,
    E_GHOST,
    E_KAREN,
    E_MERC,
    E_OGRE,
    E_STRANGER,
    E_TAV,
    LOOKUP,
    T_MERC,
    T_TAV,
    ecs_blob,
)
from tests.synth.writers import LsmfBuilder


@pytest.fixture(scope="module")
def world() -> World:
    return World(ecs_blob())


def test_lsmf_header_and_components() -> None:
    m = LSMF(ecs_blob())
    assert m.version == 1
    assert "core.v0.Level" in m.comps
    assert [c.index for c in m.order] == list(range(len(m.order)))
    assert m.entities() == [E_TAV, E_DURGE, E_KAREN, E_OGRE, E_STRANGER, E_MERC]
    days = m.comps["game.calendar.v0.DaysPassedComponent"]
    assert (days.size, days.count) == (4, 1)


def test_lsmf_rejects_other_blocks() -> None:
    with pytest.raises(ValueError, match="not an LSMF"):
        LSMF(b"JUNK" + bytes(60))


def test_lsmf_string_views() -> None:
    b = LsmfBuilder()
    off = b.put(b"hello\0tail")
    b.component("x", [b"\1"], 4)
    m = LSMF(b.build())
    assert m.string(struct.pack("<QII", off, 10, 0), 0) == "hello"
    assert m.string(struct.pack("<QII", NONE, 5, 0), 0) is None
    assert m.string(struct.pack("<QII", off, 0, 0), 0) is None
    assert m.string(struct.pack("<QII", off, 5000, 0), 0) is None
    assert m.at(off, 5) == b"hello"


def test_world_entities_and_owners(world: World) -> None:
    assert world.ents[0] == E_TAV
    assert world.idx_of(E_KAREN) == 2
    assert world.idx_of(E_GHOST) is None
    assert world.comp("game.status.v0.EmptyComponent") == {}
    assert world.comp("game.status.v0.UnownedComponent") == {}
    assert world.comp("game.missing.v0.Component") == {}
    assert world.templates()[0] == T_TAV
    assert world.templates()[4] is None
    assert world.names() == {0: "Tav il Grigio", 4: "Senza modello", 5: "Mercenaria"}


def test_world_string_view_limits(world: World) -> None:
    assert world.sv(struct.pack("<QI", NONE, 3)) is None
    assert world.sv(struct.pack("<QI", 8, 0)) is None
    assert world.sv(struct.pack("<QI", 8, 4096)) is None


def test_decode_with_lookup(world: World) -> None:
    d = world.decode(LOOKUP)
    assert [p["name"] for p in d["players"]] == ["Tav il Grigio", "Durge"]
    assert [p["name"] for p in d["party"]] == ["Tav il Grigio", "Durge", "Karen"]
    tav = d["players"][0]
    assert tav["internal"] == "S_Player_Tav"
    assert tav["abilities"] == {"STR": 17, "DEX": 14, "CON": 16, "INT": 8, "WIS": 12, "CHA": 10}
    assert tav["classes"] == [
        {"cls": "Mago", "sub": "Invocatore", "level": 3},
        {"cls": "Chierico", "sub": None, "level": 1},
    ]
    assert d["party"][2]["hp"] == [0, 22] and d["party"][2]["classes"] is None
    assert d["approval"] == [
        {
            "companion": "Karen",
            "internal": "S_Companion_Karen",
            "towards": {"Tav il Grigio": 25, E_DURGE: -5, E_GHOST: 3},
        }
    ]
    assert d["dead_globals"] == [{"name": "Orco", "internal": "S_Global_Ogre"}]
    assert (d["days_passed"], d["camp_supplies"]) == (3, 120)


def test_decode_without_lookup(world: World) -> None:
    d = world.decode()
    durge = d["players"][1]
    assert durge["name"] is None and durge["internal"] is None
    assert durge["classes"][0]["cls"].startswith("33333333")
    assert d["dead_globals"] == [{"name": None, "internal": None}]


def test_decode_minimal_world() -> None:
    """A world with only the level component: every optional part is empty."""
    b = LsmfBuilder()
    b.component("core.v0.Level", [struct.pack("<4Q", 8, 8, 8, 8)], 32)
    d = World(b.build()).decode()
    assert d == {
        "players": [],
        "party": [],
        "approval": [],
        "dead_globals": [],
        "days_passed": None,
        "camp_supplies": None,
    }


def test_roster_kinds(world: World) -> None:
    """Avatars are players, rated entities companions, other named ones hirelings; entities
    without a template (``E_STRANGER``) are left out."""
    roster = world.roster(LOOKUP)
    assert [(c["name"], c["kind"]) for c in roster] == [
        ("Durge", "player"),
        ("Tav il Grigio", "player"),
        ("Karen", "companion"),
        ("Mercenaria", "hireling"),
    ]
    merc = roster[-1]
    assert merc == {
        "template": T_MERC,
        "name": "Mercenaria",
        "internal": None,
        "kind": "hireling",
        "level": 2,
        "classes": None,
    }
    assert roster[1]["classes"][0] == {"cls": "Mago", "sub": "Invocatore", "level": 3}


def test_roster_minimal_world() -> None:
    b = LsmfBuilder()
    b.component("core.v0.Level", [struct.pack("<4Q", 8, 8, 8, 8)], 32)
    assert World(b.build()).roster() == []
