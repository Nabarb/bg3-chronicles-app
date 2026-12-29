"""Structured facts (M4-12): the answers, their moments and that every source can be found."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles import events as E
from bg3chronicles import facts as F
from bg3chronicles.sessions import SessionStore
from bg3chronicles.sessions import chronicle as C
from bg3chronicles.snapshots import SnapshotStore
from tests.unit.test_chronicle import SHART
from tests.unit.test_cli import run
from tests.unit.test_events import STATES
from tests.unit.test_events import store as store  # the campaign: three saves and two logs

S4, S5 = "2026-12-03_s04", "2026-12-10_s05"


def edit(store: SessionStore, sid: str, **changes: Any) -> None:
    path = store.snapshots.path(sid) / "state.json"
    path.write_text(json.dumps({**STATES[sid], **changes}), "utf-8")


def sources(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        yield from value.get("sources") or []
        for v in value.values():
            yield from sources(v)
    elif isinstance(value, list):
        for v in value:
            yield from sources(v)


def follow(store: SessionStore, src: dict[str, Any]) -> Any:
    """What a source points to; fails when it is not there."""
    if "path" in src:
        found = json.loads(
            (store.snapshots.path(src["snapshot"]) / "state.json").read_text("utf-8")
        )
        for part in src["path"].split("/")[1:]:
            part = part.replace("~1", "/").replace("~0", "~")
            found = found[int(part)] if isinstance(found, list) else found[part]
        return found
    if "log" in src:
        lines = [e for e in C.events(store, src["session"]) if e["log"] == src["log"]]
        return next(e for e in lines if "n" not in src or e["n"] == src["n"])
    return [store.snapshots.meta(s) for s in src["diff"]]


@pytest.mark.parametrize("name", list(F.TOOLS))
def test_every_answer_has_sources(store: SessionStore, name: str) -> None:
    flags = ["DEN_Goblin_State_Freed", "ORI_Shadowheart_State_Dating"]
    edit(store, "s05", flags_true=flags)
    answer = F.call(store, name)
    json.dumps(answer)
    found = list(sources(answer))
    assert found
    for src in found:
        follow(store, src)


def test_approval(store: SessionStore) -> None:
    answer = F.approval(store, "shadow heart", "Calcalaida")  # any spelling, or the player
    (row,) = answer["approval"]
    (annie,) = row["towards"]
    # 10 in the first save, then 20 and 22 in the log, 12 a week later; the last save says 22
    assert [p["value"] for p in annie["history"]] == [10, 20, 22, 12, 22]
    assert [p.get("delta") for p in annie["history"]] == [None, 10, 2, -10, 10]
    assert annie["history"][0]["time_quality"] == "before"
    assert annie["history"][2] == {
        "value": 22, "delta": 2, "at": "2026-12-03T21:33:30.000Z", "time_quality": "exact",
        "sources": [{"log": "20261203212848", "n": 12, "session": S4}],
    }  # fmt: skip
    assert annie["since"]["time_quality"] == "window"
    assert follow(store, annie["sources"][0]) == annie["value"] == 22

    then = F.approval(store, at=S4)["approval"][0]["towards"][0]
    assert then["value"] == 22 and then["since"]["at"] == "2026-12-03T21:33:30.000Z"
    assert [follow(store, s) for s in then["sources"]][1] == 22  # and the save after says so too
    assert F.approval(store, at="2026-12-03T21:33:10Z")["approval"][0]["towards"][0]["value"] == 20
    assert answer["moment"] == {"at": "now", "snapshot": "s05", "game_day": None,
                                "saved_at": "2026-12-10T23:49:28.000Z"}  # fmt: skip


def test_highest_since(store: SessionStore) -> None:
    def save(sid: str, **towards: int) -> None:
        ecs = STATES[sid]["ecs"] | {"approval": [{"companion": "Gale", "towards": towards}]}
        edit(store, sid, ecs=ecs)

    save("s03", Annie=5, Nab=9)
    save("s04", Annie=12, Nab=9)
    save("s05", Annie=15, Nab=9)
    top = F.approval(store, "Gale")["approval"][0]["highest"]
    assert top["who"] == ["Annie"] and top["value"] == 15
    assert (top["since"]["at_from"][:10], top["since"]["at"][:10]) == ("2026-11-27", "2026-12-03")
    assert [follow(store, s) for s in top["sources"]] == [12]
    # someone else going down can make the leader, and two can share it
    save("s04", Annie=5, Nab=2)
    save("s05", Annie=5, Nab=5)
    top = F.approval(store, "Gale", "Annie", "s04")["approval"][0]["highest"]
    assert top["who"] == ["Annie"] and [follow(store, s) for s in top["sources"]] == [2]
    assert F.approval(store, "Gale")["approval"][0]["highest"]["who"] == ["Annie", "Nab"]


def test_relationships(store: SessionStore) -> None:
    assert F.relationships(store)["relationships"] == []
    edit(store, "s04", flags_true=["ORI_State_ShadowheartIsDating"])
    edit(store, "s05", flags_true=[
        "ORI_Shadowheart_State_Dating", "ORI_State_ShadowheartIsDating",
        "ORI_Shadowheart_State_CanAskDating", "ORI_Shadowheart_State_NotDating",
        "ORI_State_WasPartneredWithShadowheart", "DEN_Dating_Shadowheart",
    ])  # fmt: skip
    (love,) = F.relationships(store, "Shadowheart")["relationships"]
    assert love["relationship"] == "dating" and love["with"] is None
    assert love["since"]["at"] == "2026-12-03T23:58:03.000Z" and len(love["sources"]) == 2


def test_choices(store: SessionStore) -> None:
    edit(store, "s03", flags_true=["DEN_Goblin_State_Freed"])
    edit(store, "s04", flags_true=[
        "DEN_Goblin_State_Freed", "HAG_Hag_State_PermaDefeated", "HAG_Hag_State_Defeated",
        "MOO_Jailbreak_State_TieflingsInJail",  # the table has not been there
        "UND_DeadInTheWater_State_Started",  # the quest's name, not a death
        "GOB_Priest_State_CanBeKilled", "0230af84-3a12-0974-ba2a-2ec6636fc797",
    ])  # fmt: skip
    edit(store, "s05", flags_true=["DEN_Goblin_State_Freed", "HAG_Hag_State_Defeated"],
         flags_false=["DEN_Kid_State_Saved"])  # fmt: skip
    every = F.choices(store)["choices"]
    assert [c["flag"] for c in every] == ["DEN_Goblin_State_Freed", "HAG_Hag_State_Defeated"]
    assert every[0]["area"] == "DEN" and every[0]["since"]["time_quality"] == "before"
    assert [c["flag"] for c in F.choices(store, session=4)["choices"]] == ["HAG_Hag_State_Defeated"]
    assert F.choices(store, session=S5)["choices"] == []


def test_party(store: SessionStore) -> None:
    party = F.party(store, at="s04")
    assert [p["name"] for p in party["party"]] == ["Annie", "Shadowheart", "Gale"]
    assert party["party"][0]["player"] == "Calcalaida" and party["party"][0]["level"] == 6
    assert party["party"][0]["since"]["time_quality"] == "before"
    assert party["party"][2]["since"]["time_quality"] == "window"
    assert [(e["kind"], e["who"]) for e in party["changes"]] == [
        ("level.up", ["Annie"]), ("party.join", ["Gale"])]  # fmt: skip
    assert [p["name"] for p in F.party(store)["party"]] == ["Annie", "Shadowheart"]
    # half an evening: the save is the one before, the log says what came after it
    early = F.party(store, at="2026-12-03T21:45:00Z")
    assert early["moment"]["snapshot"] == "s03" and early["party"][0]["level"] == 5
    assert [e["kind"] for e in early["later"]] == ["level.up"]


def test_party_of_old_extractions(store: SessionStore) -> None:
    plain = [{"name": None, "origin": "Shadowheart", "cls": "Cleric", "sub": "LifeDomain"}]
    edit(store, "s05", ecs={}, party=plain)
    (one,) = F.party(store)["party"]
    assert one["name"] == "Shadowheart" and one["classes"] == "Cleric (LifeDomain)"
    # sheets whose classes are only ids: the names come from the party
    ids = [{"template": SHART, "name": "Shadowheart",
            "classes": [{"cls": "92cd50b6-eb1b-4824-8adb-853e90c34c90", "level": 5}]}]  # fmt: skip
    edit(store, "s05", ecs={"party": ids}, party=plain)
    assert F.party(store)["party"][0]["classes"] == "Cleric (LifeDomain)"


def test_quests(store: SessionStore) -> None:
    text = {"schema_version": 1, "quests": {
        "Q1": {"title": "The First", "steps": [{"id": "b", "text": "Reached b."}]}}}  # fmt: skip
    folder = store.snapshots.path("s05")
    (folder / "state_text.json").write_text(json.dumps(text), "utf-8")
    everything = F.quests(store)["quests"]
    assert [(q["id"], q["status"]) for q in everything] == [
        ("Q2", "open"), ("Q1", "open"), ("Q4", "done"), ("Q3", "done")]  # fmt: skip
    assert all(len(q["steps"]) == 1 for q in everything)  # the latest only: a short answer
    (first,) = F.quests(store, quest="first")["quests"]
    assert first["steps_reached"] == 2 and first["steps"][1]["text"] == "Reached b."
    assert first["steps"][1]["when"]["at"] == "2026-12-03T21:41:00.000Z"
    assert "when" not in first["steps"][0]  # reached before the first save
    done = {q["id"]: q for q in F.quests(store, status="done")["quests"]}
    assert set(done) == {"Q3", "Q4"} and done["Q4"]["done"]["at"] == "2026-12-10T22:00:00.000Z"
    assert F.quests(store, quest="Q3", status="open")["quests"] == []
    assert [q["id"] for q in F.quests(store, status="done", at="4")["quests"]] == ["Q3"]


def test_deaths(store: SessionStore) -> None:
    ecs = STATES["s03"]["ecs"] | {"dead_globals": [{"name": "Zevlor"}, {"name": None}]}
    edit(store, "s03", ecs=ecs)
    dead = F.deaths(store)
    (one,) = dead["party"]
    assert one["who"] == "Shadowheart" and one["at"] == "2026-12-03T21:50:00.000Z"
    assert one["undone"] is False and one["resurrected"] is None  # they rose before, not after
    assert [(d["who"], d["time_quality"]) for d in dead["characters"]] == [
        ("Zevlor", "before"), ("Kagha", "window")]  # fmt: skip
    assert F.deaths(store, at="s03")["party"] == []


def test_deaths_undone_and_resurrected(store: SessionStore, monkeypatch: Any) -> None:
    evs = E.index(store)
    death = next(e for e in evs if e["kind"] == "death" and "log" in e["sources"][0])
    risen = next(e for e in evs if e["kind"] == "resurrect")
    lost = death | {"at": "2026-12-03T21:20:00.000Z", "undone": True}
    back = risen | {"at": "2026-12-03T21:55:00.000Z"}
    monkeypatch.setattr(E, "index", lambda _s: [lost, death, back])
    first, second = F.deaths(store)["party"]
    assert first["undone"] is True and first["resurrected"] is None
    assert second["resurrected"]["at"] == "2026-12-03T21:55:00.000Z"


def test_fights(store: SessionStore) -> None:
    all_ = F.fights(store)
    assert [s["number"] for s in all_["sessions"]] == [4, 5]
    assert all_["totals"]["kills"] == {"Annie": 1} and all_["totals"]["mvp"]["who"] == "Annie"
    assert [f["rounds"] for f in all_["fights"]] == [2, 0]
    assert F.fights(store, session="5")["fights"] == []


def test_moments_and_refusals(store: SessionStore, tmp_path: Path) -> None:
    def refused(code: str, name: str, args: dict[str, Any]) -> F.FactsError:
        with pytest.raises(F.FactsError) as err:
            F.call(store, name, args)
        assert err.value.code == code
        return err.value

    assert "4 (2026-12-03_s04)" in refused("facts_no_session", "party", {"at": 9}).params["known"]
    assert (
        refused("facts_no_name", "approval", {"companion": "Gale"}).params["known"] == "Shadowheart"
    )
    refused("facts_no_snapshot", "party", {"at": "2020-01-01T00:00:00Z"})
    refused("facts_no_quest", "quests", {"quest": "nothing"})
    refused("facts_no_tool", "advice", {})
    refused("facts_bad_argument", "party", {"when": "now"})
    refused("facts_bad_argument", "party", {"at": True})
    refused("facts_bad_argument", "quests", {"status": "lost"})
    assert F.call(store, "quests", {"status": "", "quest": None})["quests"]
    empty = SessionStore.open(SnapshotStore.open(tmp_path / "empty"))
    store = empty
    refused("facts_no_snapshot", "party", {})
    assert F.fights(empty)["fights"] == []


def test_session_without_a_save(store: SessionStore, monkeypatch: Any) -> None:
    real = store.get
    monkeypatch.setattr(store, "get", lambda sid: real(sid) | {"snapshot_after": None})
    assert F.moment(store, 5).at == real(S5)["interval"]["end"]
    monkeypatch.setattr(store, "get", lambda sid: {"interval": {"end": None}})
    with pytest.raises(F.FactsError):
        F.moment(store, 5)


def test_nothing_is_written_but_the_index(store: SessionStore) -> None:
    def files() -> dict[str, bytes]:
        paths = [p for p in store.root.rglob("*") if p.is_file()]
        return {
            str(p): p.read_bytes() for p in paths if E.DIR not in p.relative_to(store.root).parts
        }

    before = files()
    for name in F.TOOLS:
        F.call(store, name)
    assert files() == before


def test_schemas() -> None:
    for name, tool in F.TOOLS.items():
        assert tool.name == name and tool.schema["additionalProperties"] is False
        assert all(p["type"] == "string" for p in tool.params.values())


def test_cli(store: SessionStore, saves: Path) -> None:
    run("setup", "--ui-language", "en")
    camp = str(store.root)
    code, out, _ = run("facts", "approval", "companion=Shadowheart", "at=4", "--campaign", camp)
    assert code == 0 and json.loads(out)["approval"][0]["highest"]["who"] == ["Annie"]
    code, _, err = run("facts", "approval", "companion=Bob", "--campaign", camp)
    assert code == 1 and err == 'Nothing is known about "Bob". The names are: Shadowheart.\n'


from tests.unit.test_cli import saves as saves  # noqa: E402  the fixture
