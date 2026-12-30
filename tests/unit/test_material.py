"""The richer material of the journal (M4-16): the saves of the evening one after the other, the
condensed log with its ids, only the deaths someone saw, a name for who speaks."""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles.sessions import SessionStore
from bg3chronicles.sessions import chronicle as C
from bg3chronicles.write import drafts, journal, material, review, sources
from tests.unit import test_journal as TJ
from tests.unit.test_chronicle import rec, write_sitting
from tests.unit.test_combats import ANNIE, ESTHER, GHOUL, NAB, foe, log

DAY = "2026-12-03"  # the recording starts at 21:25:07.542, the last save is at 21:30:07.542


def state(**changes: Any) -> dict[str, Any]:
    return {**copy.deepcopy(TJ.BEFORE), "dialogs": [], **changes}


def add_save(store: SessionStore, sid: str, clock: str, data: dict[str, Any]) -> None:
    folder = store.snapshots.path(sid)
    shutil.copytree(store.snapshots.path("s04"), folder)
    meta = json.loads((folder / "meta.json").read_text("utf-8"))
    meta.update(snapshot_id=sid, save_time=f"{DAY}T{clock}Z")
    (folder / "meta.json").write_text(json.dumps(meta), "utf-8")
    (folder / "state.json").write_text(json.dumps(data), "utf-8")
    store.snapshots.rebuild_index()


def set_state(store: SessionStore, sid: str, data: dict[str, Any]) -> None:
    (store.snapshots.path(sid) / "state.json").write_text(json.dumps(data), "utf-8")


def add_log(store: SessionStore, sid: str, root: Path, *lines: tuple[str, str, Any]) -> None:
    records = [rec(0, f"{DAY} 21:25:08", "session_start", version="0.4.0")]
    records += [rec(n, f"{DAY} {at}", k, **d) for n, (at, k, d) in enumerate(lines, 1)]
    write_sitting(root, "20261203212508", records)
    C.import_logs(store, sid, root, ["20261203212508"])


# --------------------------------------------------------------------------- the saves


HALSIN = {"file": "CAMP_Halsin", "day": 2, "t": 1100, "speaker": "Halsin"}
QUEST = {"steps": ["n1"], "category": "Active"}


def three_saves(tmp_path: Path) -> tuple[SessionStore, str]:
    """Before the evening, two minutes in, four minutes in, and at the end."""
    store, sid = TJ.session(tmp_path)
    egg = TJ.BEFORE["quests"]["Q_Egg"]
    first = state(game_time_s=1200, dialogs=[HALSIN], quests={"Q_Egg": egg, "Q_New": QUEST},
                  inventory={"o1": ["OBJ_Rock", "WPN_Sword", "WPN_Bow"]})  # fmt: skip
    last = copy.deepcopy(first)
    last.update(game_time_s=1500, inventory={"o1": ["OBJ_Rock", "WPN_Sword", "ARM_Hat"]})
    last["quests"]["Q_Egg"] = {"steps": ["s1", "s2"], "category": "Active"}
    add_save(store, "mid", "21:27:07.542", first)
    set_state(store, "s04", last)
    texts = {"WPN_Sword": "Sword", "WPN_Bow": "Bow", "ARM_Hat": "Hat"}
    (store.snapshots.path("s04") / "state_text.json").write_text(
        json.dumps({**TJ.TEXT, "items": texts}), "utf-8")  # fmt: skip
    (store.snapshots.path("mid") / "state_text.json").write_text(
        json.dumps({**TJ.TEXT, "items": texts}), "utf-8")  # fmt: skip
    return store, sid


def test_when_things_changed(tmp_path: Path) -> None:
    store, sid = three_saves(tmp_path)
    assert store.get(sid)["snapshots_inside"] == ["mid", "s04"]
    m = material.build(store, sid, None)
    assert m.sources["snapshots_between"] == ["mid"]
    by = {(f["kind"], f.get("quest") or f.get("item") or f.get("speaker")): f for f in m.facts}
    new, egg = by["quest_new", "Find the Relic"], by["quest_update", "Steal an Egg"]
    assert (new["between"], new["snapshot"]) == (["start", "0:02:00"], "mid")
    assert (egg["between"], egg["snapshot"]) == (["0:02:00", "0:05:00"], "s04")
    # in the last save too, told once
    assert [f["file"] for f in m.facts if f["kind"] == "dialog"] == ["CAMP_Halsin"]
    # what the evening left, with the moment it came: the bow is gone again
    assert by["item_gained", "Sword"]["between"] == ["start", "0:02:00"]
    assert by["item_gained", "Hat"]["between"] == ["0:02:00", "0:05:00"]
    assert ("item_gained", "Bow") not in by
    sent = m.facts_json()
    assert '"between":["start","0:02:00"]' in sent.replace(" ", "")
    assert '"snapshot"' not in sent and '"step_ids"' not in sent


def test_one_save_as_before(tmp_path: Path) -> None:
    store, sid = TJ.session(tmp_path)
    m = material.build(store, sid, None)
    assert m.sources["snapshots_between"] == []
    assert not any("between" in f or "snapshot" in f for f in m.facts)


@pytest.mark.parametrize(
    "undone",
    [
        {"quests": {"Q_Lost": {"steps": ["x"], "category": "Active"}}},  # a step undone
        {"quests": {}, "game_time_s": 9000},  # played longer than the last save
        None,  # not read yet
    ],
)
def test_a_save_undone_by_a_reload(tmp_path: Path, undone: dict[str, Any] | None) -> None:
    store, sid = three_saves(tmp_path)
    if undone is None:
        (store.snapshots.path("mid") / "state.json").unlink()
    else:
        set_state(store, "mid", state(**undone))
    m = material.build(store, sid, None)
    assert m.sources["snapshots_between"] == []


def test_a_last_save_chosen_by_hand(tmp_path: Path) -> None:
    store, sid = three_saves(tmp_path)
    store.update(sid, snapshot_after="s03", snapshot_before=None)
    assert material.build(store, sid, None).sources["snapshots_between"] == []


# --------------------------------------------------------------------------- deaths


def test_deaths_someone_saw() -> None:
    evs = log(
        ("21:00:00", "died", {"who": foe(7, "Elegis")}),  # a body on the ground
        ("21:01:00", "hit", {"by": NAB, "target": ESTHER, "dmg": 9}),
        ("21:01:01", "kill", {"by": NAB, "target": ESTHER}),
    )
    lines = [
        {"id": "L0001", "text": "Fank è morto, finalmente"},
        {"id": "L0002", "text": "Chi è Toron?"},
        {"id": "L0003", "text": "è morta Komira la rossa"},
    ]
    names = ["Elegis", "Lady Esther", "Fank", "Toron", "Komira the Red", "Al"]
    assert material.confirmed_deaths(names, evs, lines) == {
        "Lady Esther": {"when": evs[2]["at"]},
        "Fank": {"lines": ["L0001"]},
    }


def test_deaths_undone_by_a_reload(tmp_path: Path) -> None:
    store, sid = TJ.session(tmp_path)
    dead = TJ.after_state()
    dead["ecs"]["dead_globals"] = [{"name": n, "internal": n} for n in ("Gnome", "Lady Esther")]
    set_state(store, "s04", dead)
    add_log(store, sid, tmp_path / "logs", ("21:27:07.542", "kill", {"by": NAB, "target": ESTHER}))
    m = material.build(store, sid, None)
    (death,) = [f for f in m.facts if f["kind"] == "death"]
    assert (death["name"], death["at"]) == ("Lady Esther", "0:02:00")
    assert m.sources["deaths_unconfirmed"] == ["Gnome"]


# --------------------------------------------------------------------------- dialogs


def test_who_speaks(tmp_path: Path) -> None:
    store, sid = TJ.session(tmp_path)
    data = TJ.after_state()
    data["ecs"]["players"] = [{"name": "Nab"}]
    data["dialogs"] = [
        {"file": "CAMP_Voss_InParty", "t": 1500},
        {"file": "CAMP_Sleep", "t": 1600},
        {"file": "CAMP_Sleep", "t": 1600},  # once per player
        {"file": "CAMP_Voss_InParty", "t": 1700},
    ]
    set_state(store, "s04", data)
    said = [{"who": w, "text": "secret words"} for w in ("Narrator", "Nab", "Voss", "Voss")]
    (store.snapshots.path("s04") / "dialogs_text.json").write_text(json.dumps({"dialogs": [
        {"file": "CAMP_Voss_InParty", "t": 1500, "lines": said},
        {"file": "CAMP_Sleep", "t": 1600, "lines": [{"who": "Narrator"}, {"who": "h0123abcdg1"}]},
    ]}), "utf-8")  # fmt: skip
    guid = "_01234567-89ab-cdef-0123-456789abcdef"
    add_log(
        store, sid, tmp_path / "logs",
        ("21:25:30", "dialog_start", {"dialog": "CAMP_Voss_InParty" + guid}),  # an older one
        ("21:26:07.542", "dialog_start", {"dialog": "CAMP_Voss_InParty" + guid}),
        ("21:26:30", "dialog_start", {"dialog": "CAMP_Sleep" + guid}),
        ("21:26:31", "dialog_start", {"dialog": "CAMP_Sleep" + guid}),
        ("21:27:07.542", "dialog_start", {"dialog": "CAMP_Voss_InParty" + guid}),
        ("21:40:00", "dialog_start", {"dialog": "CAMP_Voss_InParty" + guid}),  # after the save
    )  # fmt: skip
    m = material.build(store, sid, None)
    voss, sleep, later = [f for f in m.facts if f["kind"] == "dialog"]
    assert (voss["speaker"], voss["players"], voss["at"]) == ("Voss", ["Nab"], "0:01:00")
    assert (sleep["speaker"], sleep["scene"]) == ("unknown", "Sleep")
    assert (later["speaker"], later["at"]) == ("unknown", "0:02:00")
    assert "secret words" not in json.dumps(m.to_json()) + m.facts_json()
    # in the transcript at the time of the log, not at the estimated one
    placed = {e["fact"]: e["offset_s"] for e in m.events if e["kind"] == "dialog"}
    assert placed[voss["id"]] == 60.0
    assert [r["text"] for r in m.log] == [
        f"dialog: Voss [{voss['id']}]", f"dialog: Sleep [{sleep['id']}]",
        f"dialog: Voss In Party [{later['id']}]",
    ]  # fmt: skip


# --------------------------------------------------------------------------- the log


def played(tmp_path: Path) -> tuple[SessionStore, str, material.Material]:
    store, sid = TJ.session(tmp_path)
    data = TJ.after_state()
    data["quest_titles"]["Q_Raw"] = "%%% EMPTY"
    set_state(store, "s04", data)
    add_log(
        store, sid, tmp_path / "logs",
        ("21:26:00", "combat_start", {"combat": "a"}),
        ("21:26:07.542", "round", {"combat": "a", "round": 1}),
        ("21:26:08", "spell", {"by": ANNIE, "spell": "Projectile_Fireball", "action": 1}),
        ("21:26:08", "hit", {"by": ANNIE, "target": GHOUL, "dmg": 33, "action": 1}),
        ("21:26:08", "kill", {"by": ANNIE, "target": GHOUL, "action": 1}),
        ("21:26:10", "combat_end", {"combat": "a"}),
        ("21:27:00", "quest", {"quest": "Q_New", "step": "n1"}),
        ("21:27:10", "quest", {"quest": "Q_Egg", "step": "old"}),
        ("21:27:20", "quest", {"quest": "Q_Raw", "step": "x"}),
        ("21:27:20", "quest", {"quest": "HIDDEN_Book", "step": "h"}),
        ("21:27:20", "quest", {"quest": "Q_Nobody", "step": "h"}),
    )  # fmt: skip
    return store, sid, material.build(store, sid, None)


def test_the_log_in_the_prompts(tmp_path: Path) -> None:
    store, sid, m = played(tmp_path)
    fact = {f["kind"]: f["id"] for f in m.facts}
    text = m.log_text(8_000)
    assert text is not None and text.splitlines() == [
        f"E001 [0:00:52] fight starts: Ghoul [{fact['combat']}]",
        "E002 [0:01:00] r1 Annie: Fireball -> Ghoul 33; kills Ghoul",
        f"E003 [0:01:02] r1 fight ends [{fact['combat']}]",
        f"E004 [0:01:52] quest: Find the Relic [{fact['quest_new']}]",
        "E005 [0:02:02] quest: Steal an Egg",
    ]
    short = m.log_text(45)
    assert short is not None and "less important rows left out)" in short
    assert m.log_text(1) is None
    # every row leads to lines of the log
    lines = {(e["log"], e["n"]) for e in C.events(store, sid)}
    assert all(r["lines"] and all((r["log"], n) in lines for n in r["lines"]) for r in m.log)

    for lang in journal.LANGUAGES:
        for kind in ("cronaca", "racconto"):
            p = journal.render(kind, lang, m, chronicle="C")  # type: ignore[arg-type]
            assert "E002 [0:01:00]" in p.user and '"quest_new"' in p.user
            assert "`E001`" in p.system and "(reloaded)" in p.system
            assert ("`L0001`" in p.system) == (kind == "cronaca")  # the chapter has none
        block = journal.render("blocco", lang, m, transcript="x", block=(1, 1))
        assert "E002" not in block.user and "`E001`" not in block.system
        # a small local model gets the main facts only with the chapter
        local = journal.render("racconto", lang, m, chronicle="C", provider="ollama").user
        assert '"quest_new"' in local and '"approval"' not in local and "relic." not in local
    m.log = []
    without = journal.render("cronaca", "en", m)
    assert "`E001`" not in without.system and "Game log" not in without.user


def test_reloaded_rows_say_so() -> None:
    row = {"id": "E001", "offset_s": 5.0, "text": "Nab dies", "weight": 3, "undone": True}
    m = material.Material({}, [], {}, [], [], log=[{**row, "at": "x", "round": 2}])
    assert m.log_text(100) == "E001 [0:00:05] r2 Nab dies (reloaded)"


def test_rows_are_sources(tmp_path: Path) -> None:
    store, sid, m = played(tmp_path)
    lines, facts = sources.material_ids(m.to_json())
    assert "E002" in facts and "F01" in facts and "L0001" in lines
    _, file = drafts.start_run(store, sid, m.to_json())
    drafts.add(store, sid, "cronaca", "# A\n\nAnnie burns the ghoul. [E002, F01]\n", run=1,
               material=file)  # fmt: skip
    found = {f["id"]: f for f in review.facts(store, sid, "cronaca.v001.md")}
    assert found["E002"] == {"id": "E002", "kind": "log", "at": "0:01:00",
                             "text": "Annie: Fireball -> Ghoul 33; kills Ghoul"}  # fmt: skip
    (claim,) = journal.report(store, sid, "cronaca.v001.md").claims
    assert claim.known == ["E002", "F01"] and not claim.unknown
